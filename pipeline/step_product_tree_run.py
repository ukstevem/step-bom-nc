# python/pipeline/step_product_tree_run.py
from __future__ import annotations

from pathlib import Path
import pandas as pd

from step_product_tree import step_product_tree_report


def main() -> int:
    here = Path(__file__).resolve()
    cwd = Path.cwd()

    step_path = Path(r"C:\Dev\step-bom-nc\data\2025 12-15 C25001-PSS-INTERNALS.STEP")

    print(f"[1] CWD: {cwd}")
    print(f"[2] STEP: {step_path}")
    print(f"[3] STEP exists? {step_path.exists()}")
    if not step_path.exists():
        return 2

    out_dir = here.parent / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    tree_csv = out_dir / "step_tree_names.csv"
    bom_csv_default = out_dir / "step_bom.csv"  # from report function (optional)
    bom_by_def_csv = out_dir / "step_bom_by_definition.csv"
    instances_csv = out_dir / "step_instances_leaf.csv"

    # Extract tree + default BOM (whatever the report function produces)
    df_tree, df_bom_default = step_product_tree_report(
        step_path,
        csv_tree_out=tree_csv,
        csv_bom_out=bom_csv_default,
    )

    print(f"[4] tree rows: {len(df_tree)}")
    print(f"[5] default bom rows: {len(df_bom_default)}")

    if df_tree.empty:
        print("[WARN] Tree is empty — no NAUO edges found or parsing failed.")
        print(f"\nWrote:\n  {tree_csv}\n  {bom_csv_default}")
        return 0

    # Leaf occurrences = real parts
    df_leaf = df_tree[df_tree["is_leaf"] == True].copy()  # noqa: E712
    print(f"[6] leaf occurrences: {len(df_leaf)}")

    print("\n--- sample leaf tree ---")
    print(
        df_leaf[["tree_path", "child_best_name", "child_pd", "occ_name", "occ_id_text"]]
        .head(30)
        .to_string(index=False)
    )

    # BOM by definition id (stable + correct for repeats)
    df_bom_by_def = (
        df_leaf.groupby(["child_pd", "child_best_name"], dropna=False)
        .size()
        .reset_index(name="qty")
        .sort_values(["qty", "child_best_name"], ascending=[False, True])
        .reset_index(drop=True)
    )

    print("\n--- BOM by definition (top 30) ---")
    print(df_bom_by_def.head(30).to_string(index=False))
    df_bom_by_def.to_csv(bom_by_def_csv, index=False)

    # Instance list (one row per leaf occurrence)
    df_instances = df_leaf[
        ["naou_id", "tree_path", "child_best_name", "child_pd", "occ_id_text", "occ_name"]
    ].copy()
    df_instances.to_csv(instances_csv, index=False)

    print(
        f"\nWrote:\n"
        f"  {tree_csv}\n"
        f"  {bom_csv_default}\n"
        f"  {bom_by_def_csv}\n"
        f"  {instances_csv}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
