# pipeline/runs/run_stepB_geom.py
from __future__ import annotations

from pathlib import Path
import traceback

from pipeline.stepB_geom.geometry_inventory import build_geometry_inventory


def load_step_solids(step_path: Path):
    """
    Self-contained loader:
      - STEPControl_Reader reads STEP
      - TransferRoots gives a compound
      - Explore solids
    """
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_SOLID

    reader = STEPControl_Reader()
    stat = reader.ReadFile(str(step_path))
    if stat != IFSelect_RetDone:
        raise RuntimeError(f"STEP read failed (status={stat})")

    reader.TransferRoots()
    shape = reader.OneShape()

    solids = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        solids.append(exp.Current())
        exp.Next()

    return solids


def main() -> int:
    try:
        print("[run_stepB_geom] START")

        root = Path(__file__).resolve().parents[2]
        step_path = root / "data" / "2025 12-15 C25001-PSS-INTERNALS.STEP"
        out_dir = root / "pipeline" / "out" / "stepB"
        out_dir.mkdir(parents=True, exist_ok=True)

        print("[A] root   :", root)
        print("[B] STEP   :", step_path)
        print("[C] exists?:", step_path.exists())
        print("[D] out_dir:", out_dir)

        # prove imports in this environment
        import OCC.Core  # noqa: F401
        print("[E] OCC.Core import OK")

        solids = load_step_solids(step_path)
        print("[F] solids found:", len(solids))

        df_solids, df_bom = build_geometry_inventory(solids)

        solids_csv = out_dir / "solids_geometry.csv"
        bom_csv = out_dir / "bom_by_signature.csv"

        df_solids.to_csv(solids_csv, index=False)
        df_bom.to_csv(bom_csv, index=False)

        print("[G] wrote solids:", solids_csv, "| exists?", solids_csv.exists())
        print("[H] wrote bom   :", bom_csv, "| exists?", bom_csv.exists())
        print("[I] unique sigs :", len(df_bom))
        return 0

    except Exception:
        print("[run_stepB_geom] EXCEPTION")
        print(traceback.format_exc())
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
