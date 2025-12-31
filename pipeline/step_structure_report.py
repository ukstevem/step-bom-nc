# step_structure_report.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple
import re
from collections import Counter

import pandas as pd


# --- STEP record parsing (multi-line safe) ----------------------------------

_RE_ENT = re.compile(r"^#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$", re.IGNORECASE)

def iter_step_records(path: Path) -> Iterator[str]:
    """
    Yield STEP entity records, each ending with ';'.
    Robust to multi-line entities by joining until ';'.
    """
    with path.open("r", encoding="utf-8", errors="replace") as f:
        buf: List[str] = []
        in_data = False

        for raw in f:
            line = raw.strip()
            if not line:
                continue

            up = line.upper()
            if up == "DATA;":
                in_data = True
                continue
            if not in_data:
                continue
            if up.startswith("ENDSEC"):
                break

            if line.startswith("#"):
                if buf:
                    rec = " ".join(buf).strip()
                    if rec.endswith(";"):
                        yield rec
                    buf = []
                buf.append(line)
                if line.endswith(";"):
                    yield " ".join(buf).strip()
                    buf = []
            else:
                if buf:
                    buf.append(line)
                    if line.endswith(";"):
                        yield " ".join(buf).strip()
                        buf = []

        if buf:
            rec = " ".join(buf).strip()
            if rec.endswith(";"):
                yield rec


def parse_entity(rec: str) -> Optional[Tuple[int, str, str]]:
    m = _RE_ENT.match(rec)
    if not m:
        return None
    eid = int(m.group(1))
    etype = m.group(2).upper()
    args = m.group(3)
    return (eid, etype, args)


def split_top_args(argstr: str) -> List[str]:
    """
    Split STEP arg string by commas at top-level (respect parentheses + quoted strings).
    """
    out: List[str] = []
    buf: List[str] = []
    depth = 0
    in_str = False

    i = 0
    while i < len(argstr):
        ch = argstr[i]

        if ch == "'":
            # doubled quotes escape: 'Bob''s'
            if in_str and i + 1 < len(argstr) and argstr[i + 1] == "'":
                buf.append("''")
                i += 2
                continue
            in_str = not in_str
            buf.append(ch)
            i += 1
            continue

        if not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                out.append("".join(buf).strip())
                buf = []
                i += 1
                continue

        buf.append(ch)
        i += 1

    if buf:
        out.append("".join(buf).strip())
    return out


def unquote(s: str) -> str:
    s = (s or "").strip()
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        s = s[1:-1].replace("''", "'")
    return s


def looks_like_code(s: str) -> bool:
    if not s:
        return False
    has_digit = any(c.isdigit() for c in s)
    has_sep = any(c in s for c in "-_.")
    return has_digit and has_sep


def first_refs(argstr: str, limit: int = 20) -> List[int]:
    """
    Quick reference extractor: finds #123 occurrences in args.
    """
    refs = [int(x) for x in re.findall(r"#(\d+)", argstr)]
    return refs[:limit]


@dataclass(frozen=True)
class StepStructureOutputs:
    df_entity_counts: pd.DataFrame
    df_products: pd.DataFrame
    df_key_constructs: pd.DataFrame
    df_text_hits: pd.DataFrame


def step_structure_report(
    step_path: str | Path,
    *,
    out_dir: str | Path = "out",
    text_patterns: Optional[List[str]] = None,
    max_hits_per_pattern: int = 200,
) -> StepStructureOutputs:
    """
    Step A: Text-only structure report.
    Writes CSVs and returns DataFrames.
    """
    step_path = Path(step_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if text_patterns is None:
        text_patterns = [
            "S355", "S275", "S460",
            "AISI", "304", "316",
            "STAINLESS", "GALV",
            "ALUMIN", "MATERIAL",
        ]

    type_counts: Counter[str] = Counter()
    products: List[Dict[str, object]] = []

    # For presence/diagnostic only (don’t try to fully reconstruct yet)
    key_types = [
        "NEXT_ASSEMBLY_USAGE_OCCURRENCE",
        "CONTEXT_DEPENDENT_SHAPE_REPRESENTATION",
        "REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION",
        "ITEM_DEFINED_TRANSFORMATION",
        "MAPPED_ITEM",
        "SHAPE_REPRESENTATION_RELATIONSHIP",
        "PRODUCT_DEFINITION",
        "PRODUCT_DEFINITION_FORMATION",
        "PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE",
        "PROPERTY_DEFINITION",
        "PROPERTY_DEFINITION_REPRESENTATION",
        "DESCRIPTIVE_REPRESENTATION_ITEM",
        "MEASURE_REPRESENTATION_ITEM",
    ]
    key_counts: Counter[str] = Counter()

    # Material-ish / property-ish string hits
    compiled = [(p, re.compile(re.escape(p), re.IGNORECASE)) for p in text_patterns]
    hits: List[Dict[str, object]] = []
    hit_tally: Dict[str, int] = {p: 0 for p in text_patterns}

    for rec in iter_step_records(step_path):
        parsed = parse_entity(rec)
        if not parsed:
            continue
        eid, etype, args = parsed

        type_counts[etype] += 1
        if etype in key_counts or etype in key_types:
            key_counts[etype] += 1

        if etype == "PRODUCT":
            a = split_top_args(args)
            code = unquote(a[0]) if len(a) > 0 else ""
            name = unquote(a[1]) if len(a) > 1 else ""
            desc = unquote(a[2]) if len(a) > 2 else ""
            if looks_like_code(code):
                best = code
            elif name:
                best = name
            elif code:
                best = code
            else:
                best = f"PRODUCT#{eid}"

            products.append({
                "product_id": eid,
                "product_code": code,
                "product_name": name,
                "product_desc": desc,
                "best_label": best,
            })

        # cheap text hit scan for "maybe material"
        for pat, rx in compiled:
            if hit_tally[pat] >= max_hits_per_pattern:
                continue
            if rx.search(rec):
                hit_tally[pat] += 1
                hits.append({
                    "pattern": pat,
                    "entity_id": eid,
                    "entity_type": etype,
                    "snippet": rec[:220],
                    "refs_sample": first_refs(args, limit=10),
                })

    df_entity_counts = (
        pd.DataFrame([{"entity_type": k, "count": int(v)} for k, v in type_counts.items()])
        .sort_values("count", ascending=False)
        .reset_index(drop=True)
    )

    df_products = (
        pd.DataFrame(products)
        .sort_values(["best_label", "product_id"], ascending=[True, True])
        .reset_index(drop=True)
    )

    df_key_constructs = (
        pd.DataFrame([{"entity_type": k, "count": int(v)} for k, v in key_counts.items()])
        .sort_values("count", ascending=False)
        .reset_index(drop=True)
    )

    df_text_hits = pd.DataFrame(hits).reset_index(drop=True)

    # write outputs
    df_entity_counts.to_csv(out_dir / "step_entity_counts.csv", index=False)
    df_products.to_csv(out_dir / "step_products.csv", index=False)
    df_key_constructs.to_csv(out_dir / "step_key_constructs.csv", index=False)
    df_text_hits.to_csv(out_dir / "step_text_hits.csv", index=False)

    return StepStructureOutputs(
        df_entity_counts=df_entity_counts,
        df_products=df_products,
        df_key_constructs=df_key_constructs,
        df_text_hits=df_text_hits,
    )
