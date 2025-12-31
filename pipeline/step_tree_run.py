# step_tree_run.py
from __future__ import annotations

from pathlib import Path
import traceback


def main() -> int:
    try:
        step_path = Path(r"../data/2025 12-15 C25001-PSS-INTERNALS.step")
        out_dir = Path(r"./out")
        out_dir.mkdir(parents=True, exist_ok=True)

        print("[A] CWD:", Path.cwd(), flush=True)
        print("[B] STEP:", step_path.resolve(), flush=True)
        print("[C] STEP exists?", step_path.exists(), flush=True)
        if not step_path.exists():
            return 2

        print("\n[D] STEPControl sanity (bbox-only)...", flush=True)
        from step_tree_report import stepcontrol_geometry_sanity
        print("    ", stepcontrol_geometry_sanity(step_path), flush=True)

        print("\n[E] Extracting PRODUCT/NAUO tree names (text-only)...", flush=True)
        from step_tree_names_text import extract_step_product_tree_names

        df = extract_step_product_tree_names(step_path, csv_out=out_dir / "step_product_tree.csv")
        print(df[["product_code","product_name","best_label"]].head(50))

        print(df[["product_id", "parent_product_id", "product_name", "tree_path", "is_root"]].head(80).to_string(index=False), flush=True)
        print("[G] wrote:", (out_dir / "step_product_tree.csv").resolve(), flush=True)
        return 0

    except Exception:
        print("[EXCEPTION]", flush=True)
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
