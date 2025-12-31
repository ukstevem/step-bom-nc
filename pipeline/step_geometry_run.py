# python/pipeline/step_geometry_run.py
from __future__ import annotations

from pathlib import Path
from step_geometry_inventory import step_geometry_inventory


def main() -> int:
    step_path = Path(r"C:\Dev\step-bom-nc\data\2025 12-15 C25001-PSS-INTERNALS.STEP")

    out_dir = Path(__file__).resolve().parent / "out" / "stepB"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("[A] STEP:", step_path)
    print("[B] exists?", step_path.exists())
    print("[OUT] out_dir:", out_dir)

    if not step_path.exists():
        return 2

    try:
        out = step_geometry_inventory(
            step_path,
            out_dir=out_dir,
            bbox_step_mm=0.1,
            vol_step=10.0,
            limit=None,
        )
    except Exception as e:
        import traceback
        print("[EXCEPTION] step_geometry_inventory failed:")
        traceback.print_exc()
        return 1


    solids_csv = out_dir / "solids_geometry.csv"
    bom_csv = out_dir / "bom_by_signature.csv"

    print("[C] solids rows:", len(out.df_solids))
    print("[D] unique geometry signatures:", len(out.df_bom_by_sig))
    print("[E] wrote solids_geometry.csv?", solids_csv.exists(), solids_csv)
    print("[F] wrote bom_by_signature.csv?", bom_csv.exists(), bom_csv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
