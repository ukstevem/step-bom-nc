# python/pipeline/step_map_candidates.py
from __future__ import annotations

from pathlib import Path
import pandas as pd


def build_mapping_candidates(
    *,
    bom_by_definition_csv: str | Path,
    bom_by_signature_csv: str | Path,
    out_csv: str | Path,
    name_regex: str | None = None,
    min_max_dim: float | None = None,
) -> pd.DataFrame:
    bomA = pd.read_csv(bom_by_definition_csv)
    bomA = bomA.rename(columns={"child_pd": "def_id", "child_best_name": "def_name"})
    bomA["qty"] = pd.to_numeric(bomA["qty"], errors="coerce").fillna(0).astype(int)

    bomS = pd.read_csv(bom_by_signature_csv)
    bomS["qty"] = pd.to_numeric(bomS["qty"], errors="coerce").fillna(0).astype(int)
    bomS["max_dim"] = bomS[["bbox_dx", "bbox_dy", "bbox_dz"]].max(axis=1)

    if name_regex:
        bomA = bomA[bomA["def_name"].astype(str).str.contains(name_regex, regex=True, na=False)].copy()

    if min_max_dim is not None:
        bomS = bomS[bomS["max_dim"] >= float(min_max_dim)].copy()

    df = bomA.merge(bomS, on="qty", how="inner", suffixes=("_def", "_sig"))

    df["sig_candidates_for_def"] = df.groupby(["def_id", "def_name", "qty"])["sig_hash"].transform("nunique")
    df["defs_for_sig"] = df.groupby(["sig_hash", "qty"])["def_id"].transform("nunique")

    df = df.sort_values(
        ["sig_candidates_for_def", "defs_for_sig", "qty", "def_name", "max_dim"],
        ascending=[True, True, False, True, False],
    ).reset_index(drop=True)

    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False)
    return df


if __name__ == "__main__":
    base = Path(__file__).resolve().parent / "out"
    bom_def = base / "step_bom_by_definition.csv"
    bom_sig = base / "stepB" / "bom_by_signature.csv"
    out_csv = base / "stepB" / "mapping_candidates.csv"

    print("[MAP] bom_def:", bom_def, "exists?", bom_def.exists())
    print("[MAP] bom_sig:", bom_sig, "exists?", bom_sig.exists())
    print("[MAP] out_csv:", out_csv)

    df = build_mapping_candidates(
        bom_by_definition_csv=bom_def,
        bom_by_signature_csv=bom_sig,
        out_csv=out_csv,
        name_regex=r"^C25001-",
        min_max_dim=200.0,
    )

    print("Rows:", len(df))
    print(df.head(20).to_string(index=False))
