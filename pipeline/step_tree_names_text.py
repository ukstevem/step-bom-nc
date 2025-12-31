# step_tree_names_text.py
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any
import re
import pandas as pd

_RE_ENT = re.compile(r"^#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$", re.IGNORECASE)


def _read_step_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_entity_records(step_text: str) -> List[str]:
    """
    Return STEP entity records as single strings:
      '#123 = TYPE(args...);'
    Robust to multi-line entities by joining until ';'.
    """
    # focus on DATA section (optional, but keeps things smaller)
    u = step_text.upper()
    i_data = u.find("DATA;")
    if i_data != -1:
        step_text = step_text[i_data:]

    lines = step_text.splitlines()
    records: List[str] = []
    buf: List[str] = []

    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        # skip obvious section markers
        if ln.upper().startswith(("ISO-10303-21", "HEADER;", "ENDSEC;", "END-ISO-10303-21")):
            continue

        if ln.startswith("#"):
            # start a new record
            if buf:
                # flush previous if it never got ';'
                rec = " ".join(buf).strip()
                if rec.endswith(";"):
                    records.append(rec)
                buf = []
            buf.append(ln)
            if ln.endswith(";"):
                records.append(" ".join(buf))
                buf = []
        else:
            # continuation line
            if buf:
                buf.append(ln)
                if ln.endswith(";"):
                    records.append(" ".join(buf))
                    buf = []

    # final flush
    if buf:
        rec = " ".join(buf).strip()
        if rec.endswith(";"):
            records.append(rec)

    return records


def _parse_entities(step_text: str) -> Dict[int, Tuple[str, str]]:
    """
    id -> (TYPE, RAW_ARG_STRING)
    """
    ents: Dict[int, Tuple[str, str]] = {}
    for rec in _extract_entity_records(step_text):
        m = _RE_ENT.match(rec)
        if not m:
            continue
        eid = int(m.group(1))
        etype = m.group(2).upper()
        args = m.group(3)
        ents[eid] = (etype, args)
    return ents


def _split_top_args(argstr: str) -> List[str]:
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
            # STEP uses doubled quotes to escape inside a string: 'Bob''s'
            # We’ll toggle in_str unless it’s a doubled quote inside string.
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


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        s = s[1:-1]
        # unescape doubled quotes
        s = s.replace("''", "'")
    return s


def _ref_id(tok: str) -> Optional[int]:
    tok = tok.strip()
    if tok.startswith("#"):
        try:
            return int(tok[1:])
        except Exception:
            return None
    return None


def _looks_like_code(s: str) -> bool:
    """
    Heuristic: “codes” typically contain digits and separators like - _ .
    """
    if not s:
        return False
    has_digit = any(c.isdigit() for c in s)
    has_sep = any(c in s for c in "-_.")
    return has_digit and has_sep


def extract_step_product_tree_names(step_path: str | Path, csv_out: Optional[str | Path] = None) -> pd.DataFrame:
    """
    Text-only STEP name extraction (no OCC, no XCAF).
    Outputs one row per PRODUCT with:
      product_id, product_code, product_name, product_desc, best_label,
      parent_product_id (if NAUO+PD chain is present), tree_path, is_root
    """
    step_path = Path(step_path)
    step_text = _read_step_text(step_path)
    ents = _parse_entities(step_text)

    # PRODUCT -> {code,name,desc,best_label}
    products: Dict[int, Dict[str, str]] = {}
    for eid, (etype, args) in ents.items():
        if etype != "PRODUCT":
            continue
        a = _split_top_args(args)

        product_code = _unquote(a[0]) if len(a) > 0 else ""
        product_name = _unquote(a[1]) if len(a) > 1 else ""
        product_desc = _unquote(a[2]) if len(a) > 2 else ""

        # choose best label (for filenames / matching)
        if _looks_like_code(product_code):
            best = product_code
        elif product_name:
            best = product_name
        elif product_code:
            best = product_code
        else:
            best = f"PRODUCT#{eid}"

        products[eid] = {
            "product_code": product_code,
            "product_name": product_name,
            "product_desc": product_desc,
            "best_label": best,
        }

    # --- Try to build assembly parent/child using NAUO -> PRODUCT_DEFINITION chain (if present) ---

    # NAUO(..., relating_product_definition, related_product_definition)
    nauo_links: List[Tuple[int, int, int]] = []
    for eid, (etype, args) in ents.items():
        if etype != "NEXT_ASSEMBLY_USAGE_OCCURRENCE":
            continue
        a = _split_top_args(args)
        if len(a) >= 2:
            parent_pd = _ref_id(a[-2])
            child_pd = _ref_id(a[-1])
            if parent_pd and child_pd:
                nauo_links.append((eid, parent_pd, child_pd))

    # PRODUCT_DEFINITION -> PRODUCT_DEFINITION_FORMATION
    pd_to_pdf: Dict[int, int] = {}
    for eid, (etype, args) in ents.items():
        if etype != "PRODUCT_DEFINITION":
            continue
        a = _split_top_args(args)
        if len(a) >= 3:
            pdf = _ref_id(a[2])
            if pdf:
                pd_to_pdf[eid] = pdf

    # PRODUCT_DEFINITION_FORMATION(_WITH_SPECIFIED_SOURCE) -> PRODUCT
    pdf_to_prod: Dict[int, int] = {}
    for eid, (etype, args) in ents.items():
        if etype not in ("PRODUCT_DEFINITION_FORMATION", "PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE"):
            continue
        a = _split_top_args(args)
        if len(a) >= 3:
            prod = _ref_id(a[2])
            if prod:
                pdf_to_prod[eid] = prod

    # product parent mapping
    parent_of: Dict[int, int] = {}
    for _nauo_eid, parent_pd, child_pd in nauo_links:
        parent_pdf = pd_to_pdf.get(parent_pd)
        child_pdf = pd_to_pdf.get(child_pd)
        if not parent_pdf or not child_pdf:
            continue
        parent_prod = pdf_to_prod.get(parent_pdf)
        child_prod = pdf_to_prod.get(child_pdf)
        if not parent_prod or not child_prod:
            continue
        # only map if both are actual PRODUCTS we captured
        if parent_prod in products and child_prod in products:
            parent_of[child_prod] = parent_prod

    roots = [pid for pid in products.keys() if pid not in parent_of]

    def _tree_path(pid: int) -> str:
        seen = set()
        chain: List[str] = []
        cur = pid
        while cur in products and cur not in seen:
            seen.add(cur)
            chain.append(products[cur]["best_label"])
            cur = parent_of.get(cur, -1)
            if cur == -1:
                break
        return "/".join(reversed(chain))

    rows: List[Dict[str, Any]] = []
    for pid, info in products.items():
        rows.append({
            "product_id": pid,
            "product_code": info["product_code"],
            "product_name": info["product_name"],
            "product_desc": info["product_desc"],
            "best_label": info["best_label"],
            "parent_product_id": parent_of.get(pid),
            "tree_path": _tree_path(pid),
            "is_root": pid in roots,
        })

    df = pd.DataFrame(rows).sort_values(["is_root", "tree_path"], ascending=[False, True])

    if csv_out is not None:
        csv_out = Path(csv_out)
        csv_out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(csv_out, index=False)

    return df


# Optional CLI usage:
# python step_tree_names_text.py "path/to/file.step" "out.csv"
if __name__ == "__main__":
    import sys
    sp = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if not sp:
        raise SystemExit("Usage: python step_tree_names_text.py <file.step> [out.csv]")
    df0 = extract_step_product_tree_names(sp, csv_out=out)
    print("products:", len(df0))
    print(df0[["product_code", "product_name", "best_label"]].head(30).to_string(index=False))
