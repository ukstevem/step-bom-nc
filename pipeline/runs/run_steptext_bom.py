from __future__ import annotations

from pathlib import Path

from pipeline.stepA_text.step_entities import (
    quick_token_scan,
    count_interest_types,
    count_entity_types,
)
from pipeline.stepA_text.step_text_bom import write_stepA_outputs


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    step_path = root / "data" / "2025 12-15 C25001-PSS-INTERNALS.STEP"
    out_dir = root / "pipeline" / "out" / "stepA"

    print(f"[A] STEP: {step_path}")
    print(f"[B] exists? {step_path.exists()}")
    print(f"[C] out_dir: {out_dir}")

    if not step_path.exists():
        print("ERROR: STEP file not found.")
        return 2

    print("\n[DIAG] raw token scan (first bytes):")
    scan = quick_token_scan(step_path, ["DATA", "PRODUCT", "NEXT_ASSEMBLY_USAGE_OCCURRENCE"])
    print(f"  has 'DATA' ? {scan.get('DATA')}")
    print(f"  has 'PRODUCT' ? {scan.get('PRODUCT')}")
    print(f"  has 'NEXT_ASSEMBLY_USAGE_OCCURRENCE' ? {scan.get('NEXT_ASSEMBLY_USAGE_OCCURRENCE')}")
    print(f"  raw count 'NEXT_ASSEMBLY_USAGE_OCCURRENCE': {scan.get('count_NEXT_ASSEMBLY_USAGE_OCCURRENCE')}")

    print("\n[DIAG] full-file counts (interest types):")
    print(
        count_interest_types(step_path, [
            "NEXT_ASSEMBLY_USAGE_OCCURRENCE",
            "PRODUCT",
            "PRODUCT_DEFINITION",
            "PRODUCT_DEFINITION_FORMATION",
            "PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE",
        ])
    )

    print("\n[DIAG] entity type counts (first 20000 entities):")
    et = count_entity_types(step_path, limit=20000)
    for k, v in sorted(et.items(), key=lambda kv: -kv[1])[:15]:
        print(f"  {k:40s} {v}")

    df_def, df_bom = write_stepA_outputs(step_path, out_dir)

    print("\n[OUT]")
    print(f"[D] unique definitions: {len(df_def)}")
    print(f"[E] bom rows         : {len(df_bom)}")
    if not df_bom.empty:
        print("\nTop 20 BOM items:")
        print(df_bom.head(20).to_string(index=False))

    print("\nWrote:")
    print(f"  {out_dir / 'definitions.csv'}")
    print(f"  {out_dir / 'bom.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
