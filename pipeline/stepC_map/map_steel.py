from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

import pandas as pd


_HARDWARE_RX = r"(?i)\b(M\d+|WASHER|NUT|SETSCREW|SCREW|BOLT|PIN|RIVET)\b"
_STEELISH_RX = r"(?i)\b(C\d{4,6}-\d+-\d+|EDS-HS|EDS-HP)\b"


def _class_def(name: str) -> str:
    s = (name or "").strip()
    if not s:
        return "unknown"
    if pd.Series([s]).str.contains(_HARDWARE_RX, regex=True).iloc[0]:
        return "hardware"
    if pd.Series([s]).str.contains(_STEELISH_RX, regex=True).iloc[0]:
        return "steelish"
    return "other"


def _sorted_dims(row) -> Tuple[float, float, float]:
    dims = [float(row.get("bbox_x", 0.0)), float(row.get("bbox_y", 0.0)), float(row.get("bbox_z", 0.0))]
    dims = [abs(d) for d in dims]
    dims.sort(reverse=True)
    return dims[0], dims[1], dims[2]


def _class_sig(row) -> str:
    a, b, c = _sorted_dims(row)
    if a <= 0:
        return "unknown"
    slender = (a / max(b, 1e-9)) if b > 0 else 0.0
    # “steel-ish”: long-ish prismatic parts; “hardware-ish”: small bits
    if a > 300 and slender > 4.0 and b > 10 and c > 2:
        return "steelish"
    if a < 200 and b < 120 and c < 120:
        return "hardware"
    return "other"


def _score(def_qty: int, sig_qty: int, sig_len: float) -> float:
    # Lower is better.
    # We can’t truly match PD to sig without XCAF, so keep scoring simple & transparent.
    dq = abs(int(sig_qty) - int(def_qty))
    # prefer longer signatures when trying to map steelish defs
    len_pen = 0.0 if sig_len >= 500 else (500.0 - float(sig_len)) / 50.0
    return float(dq) + float(len_pen)


def build_steel_map(*, bom_def_csv: Path, bom_sig_csv: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    d = pd.read_csv(bom_def_csv)
    s = pd.read_csv(bom_sig_csv)

    # StepA bom.csv columns: child_pd, child_product_name, qty
    d = d.rename(columns={"child_pd": "def_pd", "child_product_name": "def_name", "qty": "def_qty"}).copy()
    d["def_name"] = d["def_name"].fillna("")
    d["def_class"] = d["def_name"].apply(_class_def)

    # StepB bom_by_signature.csv columns typically: sig_hash, qty, bbox_x, bbox_y, bbox_z, volume
    s = s.rename(columns={"qty": "sig_qty"}).copy()
    for col in ["bbox_x", "bbox_y", "bbox_z", "sig_qty"]:
        if col not in s.columns:
            s[col] = 0
    s["sig_class"] = s.apply(_class_sig, axis=1)

    # classification outputs (useful and credible)
    d.sort_values(["def_class", "def_qty"], ascending=[True, False]).to_csv(out_dir / "definitions_classified.csv", index=False)
    s.sort_values(["sig_class", "sig_qty"], ascending=[True, False]).to_csv(out_dir / "signatures_classified.csv", index=False)

    # candidates: only for steelish defs against steelish sigs
    dS = d[d["def_class"] == "steelish"].copy()
    sS = s[s["sig_class"] == "steelish"].copy()

    cand_rows = []
    if not dS.empty and not sS.empty:
        # reduce combinatorics: compare to top-N sig buckets by qty
        sS = sS.sort_values("sig_qty", ascending=False).head(2000).copy()

        for _, dr in dS.iterrows():
            def_qty = int(dr["def_qty"])
            # compute top 15 candidates
            tmp = sS.copy()
            tmp["_len"] = tmp.apply(lambda r: _sorted_dims(r)[0], axis=1)
            tmp["_score"] = tmp.apply(lambda r: _score(def_qty, int(r["sig_qty"]), float(r["_len"])), axis=1)
            tmp = tmp.sort_values(["_score", "_len"], ascending=[True, False]).head(15)

            for rank, (_, sr) in enumerate(tmp.iterrows(), start=1):
                cand_rows.append({
                    "def_pd": int(dr["def_pd"]),
                    "def_name": str(dr["def_name"]),
                    "def_qty": int(def_qty),
                    "sig_hash": str(sr.get("sig_hash", "")),
                    "sig_qty": int(sr.get("sig_qty", 0)),
                    "sig_len": float(sr["_len"]),
                    "bbox_x": float(sr.get("bbox_x", 0.0)),
                    "bbox_y": float(sr.get("bbox_y", 0.0)),
                    "bbox_z": float(sr.get("bbox_z", 0.0)),
                    "score": float(sr["_score"]),
                    "rank": int(rank),
                })

    df_cand = pd.DataFrame(cand_rows)
    df_cand.to_csv(out_dir / "mapping_candidates.csv", index=False)

    return {
        "defs": len(d),
        "defs_steelish": int((d["def_class"] == "steelish").sum()),
        "sigs": len(s),
        "sigs_steelish": int((s["sig_class"] == "steelish").sum()),
        "candidates": len(df_cand),
        "out_dir": str(out_dir),
    }
