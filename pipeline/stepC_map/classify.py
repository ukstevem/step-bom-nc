# pipeline/stepC_map/classify.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import pandas as pd


# --------------------------- IO helpers ---------------------------

def _first_col(df: pd.DataFrame, names: list[str]) -> str | None:
    cols = {c.lower(): c for c in df.columns}
    for n in names:
        if n.lower() in cols:
            return cols[n.lower()]
    return None


def load_stepA_bom(bom_csv: Path) -> pd.DataFrame:
    """
    Normalise StepA BOM to: def_pd, def_name, def_qty
    Accepts common column variants.
    """
    df = pd.read_csv(bom_csv)

    c_pd = _first_col(df, ["def_pd", "child_pd", "pd", "pd_id", "product_definition"])
    c_nm = _first_col(df, ["def_name", "child_product_name", "product_name", "name"])
    c_qt = _first_col(df, ["def_qty", "qty", "quantity", "count"])

    if c_pd is None or c_qt is None:
        raise ValueError(f"StepA BOM missing required columns. Have: {list(df.columns)}")

    out = pd.DataFrame()
    out["def_pd"] = df[c_pd]
    out["def_name"] = df[c_nm] if c_nm is not None else None
    out["def_qty"] = df[c_qt].astype(int, errors="ignore")
    return out


def load_stepB_bom_by_signature(bom_sig_csv: Path, solids_csv: Path | None = None) -> pd.DataFrame:
    """
    Normalise StepB signature BOM to:
      sig_hash, sig_qty, bbox_x, bbox_y, bbox_z, volume
    If bbox dims are missing, optionally derive from solids_geometry.csv.
    """
    b = pd.read_csv(bom_sig_csv)

    c_h = _first_col(b, ["sig_hash", "signature", "hash"])
    c_q = _first_col(b, ["sig_qty", "qty", "count", "quantity"])
    c_x = _first_col(b, ["bbox_x", "bbox_dx", "dx"])
    c_y = _first_col(b, ["bbox_y", "bbox_dy", "dy"])
    c_z = _first_col(b, ["bbox_z", "bbox_dz", "dz"])
    c_v = _first_col(b, ["volume", "vol"])

    if c_h is None or c_q is None:
        raise ValueError(f"StepB bom_by_signature missing required columns. Have: {list(b.columns)}")

    out = pd.DataFrame()
    out["sig_hash"] = b[c_h].astype(str)
    out["sig_qty"] = b[c_q].astype(int, errors="ignore")

    if c_x and c_y and c_z:
        out["bbox_x"] = b[c_x].astype(float, errors="ignore")
        out["bbox_y"] = b[c_y].astype(float, errors="ignore")
        out["bbox_z"] = b[c_z].astype(float, errors="ignore")
    else:
        out["bbox_x"] = 0.0
        out["bbox_y"] = 0.0
        out["bbox_z"] = 0.0

    out["volume"] = b[c_v].astype(float, errors="ignore") if c_v else None

    # If bbox dims missing/zero, try derive from solids file (median per sig_hash).
    if solids_csv and (out[["bbox_x", "bbox_y", "bbox_z"]] == 0).all(axis=None):
        s = pd.read_csv(solids_csv)
        sh = _first_col(s, ["sig_hash", "signature", "hash"])
        sx = _first_col(s, ["bbox_x", "bbox_dx", "dx"])
        sy = _first_col(s, ["bbox_y", "bbox_dy", "dy"])
        sz = _first_col(s, ["bbox_z", "bbox_dz", "dz"])
        sv = _first_col(s, ["volume", "vol"])
        if sh and sx and sy and sz:
            agg = s.groupby(s[sh].astype(str)).agg(
                bbox_x=(sx, "median"),
                bbox_y=(sy, "median"),
                bbox_z=(sz, "median"),
            )
            if sv:
                agg["volume"] = s.groupby(s[sh].astype(str))[sv].median()
            out = out.drop(columns=["bbox_x", "bbox_y", "bbox_z", "volume"], errors="ignore")
            out = out.merge(agg.reset_index().rename(columns={"index": "sig_hash"}), left_on="sig_hash", right_on=agg.index.name or "sig_hash", how="left")
            if "sig_hash_y" in out.columns and "sig_hash_x" in out.columns:
                out = out.rename(columns={"sig_hash_x": "sig_hash"}).drop(columns=["sig_hash_y"])
    return out


# ------------------------ classification --------------------------

def _norm_name(s: str | float | None) -> str:
    """
    Normalise names so glued tokens match reliably:
    - uppercase
    - convert '_' '-' '.' '/' to spaces
    - collapse whitespace
    """
    t = "" if s is None else str(s)
    t = t.upper()
    t = re.sub(r"[_\-\./]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t

_HARDWARE_HINT = re.compile(
    
    r"(?:^|\s)(SHCS|CSK|CAPSCREW|CAP SCREW|SOCKETZ|HEX|PIN|DOWEL|SPACERNUT|WASHER|BOLT|SCREW|SETSCREW|SET SCREWS-SCREW||STUD|ANCHOR|RIVET)(?:\s|$)|"
    r"(?:^|\s)M\d{1,3}(?:\s|$)",
    re.IGNORECASE,
)

_STEELISH_NAME = re.compile(
    r"(?:^|\s)(EDS-|C\d{3,}|STAIR|TREAD|PLATE|ANGLE|CHANNEL|BEAM|COLUMN|UB|UC|IPE|HEA|HEB|RHS|SHS|CHS)(?:\s|$)|"
    r"(?:^|\s)M\d{1,3}(?:\s|$)",
    re.IGNORECASE,
)




def classify_definition_name(name: str | float | None) -> str:
    s = _norm_name(name)
    if not s:
        return "unknown"
    if _HARDWARE_HINT.search(s):
        return "hardware"
    if _STEELISH_NAME.search(s):
        return "steel"
    return "unknown"



def _dims_sorted(x: float, y: float, z: float) -> tuple[float, float, float]:
    a = sorted([abs(float(x)), abs(float(y)), abs(float(z))], reverse=True)
    return (a[0], a[1], a[2])


def classify_signature_dims(max_dim: float, mid_dim: float, min_dim: float, qty: int) -> str:
    """
    Heuristic only (fast + stable):
    - steel: long-ish OR slender enough to be a member/plate, not a tiny fastener
    - hardware: small overall
    - review: everything else
    """
    # obvious small stuff
    if max_dim <= 200.0 and mid_dim <= 200.0:
        return "hardware"

    # obvious stock
    if max_dim >= 250.0:
        return "steel"

    # borderline: could be brackets etc.
    if max_dim >= 120.0 and (max_dim / max(1.0, mid_dim)) >= 2.5:
        return "steel"

    # high qty + small-ish tends to be hardware
    if qty >= 50 and max_dim <= 250.0 and mid_dim <= 120.0:
        return "hardware"
    
    # tiny parts fallback
    if max_dim <= 120.0 and mid_dim <= 80.0 and qty >= 20:
        return "hardware"

    return "review"


@dataclass(frozen=True)
class StepCOutputs:
    signatures_classified: Path
    steel_signatures: Path
    review_signatures: Path
    definitions_classified: Path
    hardware_bom: Path


def run_stepC_classify(stepA_bom_csv: Path, stepB_bom_sig_csv: Path, out_dir: Path, stepB_solids_csv: Path | None = None) -> StepCOutputs:
    out_dir.mkdir(parents=True, exist_ok=True)

    defs = load_stepA_bom(stepA_bom_csv)
    sigs = load_stepB_bom_by_signature(stepB_bom_sig_csv, solids_csv=stepB_solids_csv)

    # classify definitions
    defs["def_class"] = defs["def_name"].apply(classify_definition_name)

    # classify signatures using dims
    dims = sigs.apply(lambda r: _dims_sorted(r["bbox_x"], r["bbox_y"], r["bbox_z"]), axis=1, result_type="expand")
    dims.columns = ["dim_max", "dim_mid", "dim_min"]
    sigs = pd.concat([sigs, dims], axis=1)
    sigs["max_dim"] = sigs["dim_max"]
    sigs["sig_class"] = sigs.apply(
        lambda r: classify_signature_dims(float(r["dim_max"]), float(r["dim_mid"]), float(r["dim_min"]), int(r["sig_qty"])),
        axis=1,
    )

    # write outputs
    p_sig = out_dir / "signatures_classified.csv"
    p_steel = out_dir / "steel_signatures.csv"
    p_review = out_dir / "review_signatures.csv"
    p_defs = out_dir / "definitions_classified.csv"
    p_hw = out_dir / "hardware_bom.csv"

    sigs_out = sigs[["sig_hash", "sig_qty", "bbox_x", "bbox_y", "bbox_z", "volume", "max_dim", "sig_class"]].copy()
    sigs_out.to_csv(p_sig, index=False)

    sigs_out[sigs_out["sig_class"] == "steel"].sort_values(["sig_qty", "max_dim"], ascending=[False, False]).to_csv(p_steel, index=False)
    sigs_out[sigs_out["sig_class"] == "review"].sort_values(["sig_qty", "max_dim"], ascending=[False, False]).to_csv(p_review, index=False)

    defs.to_csv(p_defs, index=False)
    defs[defs["def_class"] == "hardware"][["def_pd", "def_name", "def_qty"]].sort_values("def_qty", ascending=False).to_csv(p_hw, index=False)

    return StepCOutputs(
        signatures_classified=p_sig,
        steel_signatures=p_steel,
        review_signatures=p_review,
        definitions_classified=p_defs,
        hardware_bom=p_hw,
    )
