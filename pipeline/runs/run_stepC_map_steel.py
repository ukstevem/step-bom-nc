from __future__ import annotations

from pathlib import Path

from pipeline.stepC_map.map_steel import build_steel_map


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    bom_def = root / "pipeline" / "out" / "stepA" / "bom.csv"
    bom_sig = root / "pipeline" / "out" / "stepB" / "bom_by_signature.csv"
    out_dir = root / "pipeline" / "out" / "stepC"

    print(f"[A] bom_def: {bom_def} | exists? {bom_def.exists()}")
    print(f"[B] bom_sig: {bom_sig} | exists? {bom_sig.exists()}")
    print(f"[C] out_dir: {out_dir}")

    if not bom_def.exists():
        print("ERROR: stepA bom.csv missing. Run Step A first.")
        return 2
    if not bom_sig.exists():
        print("ERROR: stepB bom_by_signature.csv missing. Run Step B first.")
        return 3

    res = build_steel_map(bom_def_csv=bom_def, bom_sig_csv=bom_sig, out_dir=out_dir)

    print("\n[OUT]")
    for k, v in res.items():
        print(f"  {k}: {v}")

    print("\nWrote:")
    print(f"  {out_dir / 'definitions_classified.csv'}")
    print(f"  {out_dir / 'signatures_classified.csv'}")
    print(f"  {out_dir / 'mapping_candidates.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
