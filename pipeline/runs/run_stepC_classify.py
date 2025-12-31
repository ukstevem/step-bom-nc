# pipeline/runs/run_stepC_classify.py
from __future__ import annotations

from pathlib import Path

from pipeline.stepC_map.classify import run_stepC_classify


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    step_path = root / "data" / "2025 12-15 C25001-PSS-INTERNALS.STEP"

    outA = root / "pipeline" / "out" / "stepA"
    outB = root / "pipeline" / "out" / "stepB"
    outC = root / "pipeline" / "out" / "stepC"

    bomA = outA / "bom.csv"
    bomB = outB / "bom_by_signature.csv"
    solidsB = outB / "solids_geometry.csv"

    print(f"[A] STEP   : {step_path}")
    print(f"[B] bomA   : {bomA} | exists? {bomA.exists()}")
    print(f"[C] bomB   : {bomB} | exists? {bomB.exists()}")
    print(f"[D] solidsB: {solidsB} | exists? {solidsB.exists()}")
    print(f"[E] outC   : {outC}")

    if not bomA.exists():
        raise SystemExit("Missing StepA output. Run: python -m pipeline.runs.run_steptext_bom")
    if not bomB.exists():
        raise SystemExit("Missing StepB output. Run: python -m pipeline.runs.run_stepB_geom")

    res = run_stepC_classify(
        stepA_bom_csv=bomA,
        stepB_bom_sig_csv=bomB,
        stepB_solids_csv=solidsB if solidsB.exists() else None,
        out_dir=outC,
    )

    print("\nWrote:")
    for p in res.__dict__.values():
        print(f"  {p}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
