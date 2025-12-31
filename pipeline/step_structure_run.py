# step_structure_run.py
from __future__ import annotations

from pathlib import Path
from step_structure_report import step_structure_report


def main() -> int:
    step_path = Path(r"../data/2025 12-15 C25001-PSS-INTERNALS.STEP")
    out_dir = Path(r"./out/stepA")

    print("[A] CWD:", Path.cwd())
    print("[B] STEP:", step_path.resolve())
    print("[C] STEP exists?", step_path.exists())
    if not step_path.exists():
        return 2

    out = step_structure_report(step_path, out_dir=out_dir)

    print("\n[D] Key constructs (structure carriers):")
    print(out.df_key_constructs.head(30).to_string(index=False))

    print("\n[E] Products sample:")
    print(out.df_products[["best_label", "product_code", "product_name"]].head(30).to_string(index=False))

    print("\n[F] Wrote CSVs to:", out_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
