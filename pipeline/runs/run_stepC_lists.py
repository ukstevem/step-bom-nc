# pipeline/runs/run_stepC_lists.py
from __future__ import annotations
from pathlib import Path
from pipeline.stepC.bom_lists import build_lists

def main() -> int:
    root = Path(__file__).resolve().parents[2]
    bom_def = root / "pipeline" / "out" / "stepA" / "bom.csv"
    bom_sig = root / "pipeline" / "out" / "stepB" / "bom_by_signature.csv"
    out_dir = root / "pipeline" / "out" / "stepC"

    print(f"[A] bom_def: {bom_def} | exists? {bom_def.is_file()}")
    print(f"[B] bom_sig: {bom_sig} | exists? {bom_sig.is_file()}")
    print(f"[C] out_dir: {out_dir}")

    if not bom_def.is_file():
        raise FileNotFoundError(f"Missing StepA output: {bom_def}")
    if not bom_sig.is_file():
        raise FileNotFoundError(f"Missing StepB output: {bom_sig}")

    hw, steel, review = build_lists(str(bom_def), str(bom_sig), str(out_dir))

    print("\nWrote:")
    print(" ", hw)
    print(" ", steel)
    print(" ", review)

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
