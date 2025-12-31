# pipeline/runs/run_stepA_text_bom.py
from __future__ import annotations
from pathlib import Path

from pipeline.stepA_text.step_entities import (
    scan_text_for_token,
    count_text_token,
)
from pipeline.stepA_text.step_bom import write_stepA_outputs

def main() -> int:
    root = Path(__file__).resolve().parents[2]
    step_path = root / "data" / "2025 12-15 C25001-PSS-INTERNALS.STEP"
    out_dir = root / "pipeline" / "out" / "stepA"

    print(f"[A] STEP: {step_path}")
    print(f"[B] exists? {step_path.is_file()}")
    print(f"[C] out_dir: {out_dir}")

    # quick diag
    tok = "NEXT_ASSEMBLY_USAGE_OCCURRENCE"
    print("\n[DIAG] token scan:")
    print("  has 'DATA' ? ", scan_text_for_token(str(step_path), "DATA;"))
    print("  has 'PRODUCT' ? ", scan_text_for_token(str(step_path), "PRODUCT"))
    print(f"  has '{tok}' ? ", scan_text_for_token(str(step_path), tok))
    print(f"  raw count '{tok}': ", count_text_token(str(step_path), tok))

    occ_csv, def_csv, bom_csv = write_stepA_outputs(str(step_path), str(out_dir))

    print("\nWrote:")
    print(" ", occ_csv)
    print(" ", def_csv)
    print(" ", bom_csv)

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
