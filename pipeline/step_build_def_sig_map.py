# python/pipeline/step_build_def_sig_map.py
from __future__ import annotations

from pathlib import Path
import pandas as pd


def build_def_primary_signature_map(
    mapping_candidates_csv: str | Path,
    out_csv: str | Path,
    out_ambig_csv: str | Path,
    out_summary_csv: str | Path,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df = pd.read_csv(mapping_candidates_csv)

    # Basic hygiene
    for c in ("qty", "sig_candidates_for_def", "defs_for_sig"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)

    # Compute max_dim if missing
    if "max_dim" not in df.columns:
        df["max_dim"] = df[["bbox_dx", "bbox_dy", "bbox_dz"]].max(axis=1)

    # Rank candidates for each definition:
    # 1) prefer signatures that appear with fewer defs (defs_for_sig asc)
    # 2) prefer defs with fewer candidate sigs (sig_candidates_for_def asc)
    # 3) prefer bigger solids (max_dim desc, then volume desc)
    df = df.sort_values(
        ["defs_for_sig", "sig_candidates_for_def", "max_dim", "volume"],
        ascending=[True, True, False, False],
        na_position="last",
    ).reset_index(drop=True)

    # Pick the top-ranked candidate per definition
    key_cols = ["def_id", "def_name", "qty"]
    df_primary = df.groupby(key_cols, dropna=False, as_index=False).head(1).copy()

    # Confidence label (honest, based on candidate-quality only)
    def conf(row) -> str:
        if row.get("defs_for_sig", 999) == 1 and row.get("sig_candidates_for_def", 999) == 1:
            return "HIGH (unique in qty-join)"
        if row.get("defs_for_sig", 999) == 1:
            return "MED (sig unique, def multi-candidate)"
        if row.get("sig_candidates_for_def", 999) == 1:
            return "MED (def unique, sig shared)"
        return "LOW (ambiguous qty-join)"

    df_primary["confidence"] = df_primary.apply(conf, axis=1)

    # Ambiguity report: which signatures are being claimed by multiple defs (in the candidate join)
    amb = (
        df.groupby(["sig_hash"], dropna=False)
          .agg(
              defs_for_sig=("def_id", "nunique"),
              defs=("def_name", lambda s: ";".join(sorted(set(map(str, s)) ))),
              qtys=("qty", lambda s: ";".join(sorted(set(map(str, s)) ))),
              max_dim=("max_dim", "max"),
          )
          .reset_index()
    )
    amb = amb[amb["defs_for_sig"] > 1].sort_values(["defs_for_sig", "max_dim"], ascending=[False, False])

    # Summary
    total_defs = df[key_cols].drop_duplicates().shape[0]
    hi = (df_primary["confidence"] == "HIGH (unique in qty-join)").sum()
    med = df_primary["confidence"].str.startswith("MED").sum()
    low = (df_primary["confidence"] == "LOW (ambiguous qty-join)").sum()

    summary = pd.DataFrame([{
        "definitions_in_candidates": total_defs,
        "primary_rows_written": len(df_primary),
        "confidence_HIGH": int(hi),
        "confidence_MED": int(med),
        "confidence_LOW": int(low),
        "pct_HIGH": (hi / total_defs * 100.0) if total_defs else 0.0,
    }])

    # Write outputs
    out_csv = Path(out_csv); out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_ambig_csv = Path(out_ambig_csv); out_ambig_csv.parent.mkdir(parents=True, exist_ok=True)
    out_summary_csv = Path(out_summary_csv); out_summary_csv.parent.mkdir(parents=True, exist_ok=True)

    df_primary.to_csv(out_csv, index=False)
    amb.to_csv(out_ambig_csv, index=False)
    summary.to_csv(out_summary_csv, index=False)

    return df_primary, amb, summary


if __name__ == "__main__":
    base = Path(__file__).resolve().parent / "out" / "stepB"
    df_primary, amb, summary = build_def_primary_signature_map(
        mapping_candidates_csv=base / "mapping_candidates.csv",
        out_csv=base / "def_primary_sig_map.csv",
        out_ambig_csv=base / "sig_ambiguity_report.csv",
        out_summary_csv=base / "def_primary_sig_map_summary.csv",
    )


    print(summary.to_string(index=False))
    print("\nTop 30 primary mappings:")
    print(df_primary[[
        "def_name", "def_id", "qty",
        "sig_hash", "max_dim", "bbox_dx", "bbox_dy", "bbox_dz", "volume",
        "sig_candidates_for_def", "defs_for_sig", "confidence"
    ]].head(30).to_string(index=False))

    print("\nAmbiguous signatures (top 20):")
    print(amb.head(20).to_string(index=False))
