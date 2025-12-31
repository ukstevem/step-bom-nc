# python/pipeline/step_product_tree.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple

import pandas as pd


# ----------------------------
# Basic STEP parsing utilities
# ----------------------------

_RE_ENTITY = re.compile(r"^\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$", re.IGNORECASE)


def _unquote(tok: str) -> Optional[str]:
    tok = tok.strip()
    if tok in ("$", "*", ""):
        return None
    if len(tok) >= 2 and tok[0] == "'" and tok[-1] == "'":
        # STEP uses '' to escape a single quote
        return tok[1:-1].replace("''", "'")
    return tok


def _ref_id(tok: str) -> Optional[int]:
    tok = tok.strip()
    m = re.match(r"^#(\d+)$", tok)
    return int(m.group(1)) if m else None


def _split_top_level_args(s: str) -> List[str]:
    """
    Split STEP arg string into top-level comma-separated tokens.
    Robust to parentheses nesting and STEP strings with '' escaping.
    Never crashes if buf contains unexpected types.
    """
    out: List[str] = []
    buf: List[str] = []
    depth = 0
    in_str = False

    i = 0
    while i < len(s):
        ch = s[i]

        if ch == "'":
            # STEP escapes a single quote inside a string by doubling it: ''
            if in_str and i + 1 < len(s) and s[i + 1] == "'":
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
                out.append("".join(map(str, buf)).strip())
                buf = []
                i += 1
                continue

        buf.append(ch)
        i += 1

    if buf:
        out.append("".join(map(str, buf)).strip())

    return out


def _iter_step_entities(step_path: str | Path):
    """
    Yields (id:int, entity_type:str, args_str:str)
    Parses DATA section entities, joining multiline records until ';'
    """
    p = Path(step_path)
    if not p.exists():
        raise FileNotFoundError(str(p))

    in_data = False
    acc: List[str] = []

    with p.open("r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()

            if not in_data:
                if line.upper().startswith("DATA;"):
                    in_data = True
                continue

            if line.upper().startswith("ENDSEC;"):
                break

            if not line or line.startswith("/*"):
                continue

            acc.append(line)
            if line.endswith(";"):
                rec = " ".join(acc)
                acc = []
                m = _RE_ENTITY.match(rec)
                if m:
                    eid = int(m.group(1))
                    etype = m.group(2).upper()
                    args = m.group(3).strip()
                    yield eid, etype, args


# ----------------------------
# Assembly-relevant structures
# ----------------------------

@dataclass(frozen=True)
class Product:
    product_id: int
    id_text: Optional[str]
    name: Optional[str]
    description: Optional[str]


@dataclass(frozen=True)
class ProductDef:
    pd_id: int
    formation_id: Optional[int]


@dataclass(frozen=True)
class PdfFormation:
    pdf_id: int
    product_id: Optional[int]


@dataclass(frozen=True)
class NAUO:
    naou_id: int
    occ_id_text: Optional[str]
    occ_name: Optional[str]
    relating_pd: Optional[int]
    related_pd: Optional[int]


def _prefer_name(*vals: Optional[str]) -> Optional[str]:
    for v in vals:
        if v is not None and str(v).strip():
            return str(v).strip()
    return None


def step_product_tree_report(
    step_path: str | Path,
    *,
    csv_tree_out: str | Path | None = None,
    csv_bom_out: str | Path | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    STEP A:
      - Extract PRODUCT / PRODUCT_DEFINITION chains
      - Extract NEXT_ASSEMBLY_USAGE_OCCURRENCE edges
      - Build a tree-path list + a BOM (counts)

    Returns:
      df_tree: one row per NAUO (occurrence edge)
      df_bom:  counts grouped by definition/product name
    """
    # 1) Collect entities
    products: Dict[int, Product] = {}
    pdfs: Dict[int, PdfFormation] = {}
    pdefs: Dict[int, ProductDef] = {}
    naous: List[NAUO] = []

    for eid, etype, args_str in _iter_step_entities(step_path):
        args = _split_top_level_args(args_str)

        if etype == "PRODUCT":
            # PRODUCT('id','name','desc', ... )
            id_text = _unquote(args[0]) if len(args) > 0 else None
            name = _unquote(args[1]) if len(args) > 1 else None
            desc = _unquote(args[2]) if len(args) > 2 else None
            products[eid] = Product(eid, id_text, name, desc)

        elif etype == "PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE":
            # (..., #product, .SOURCE.)
            # typical: ('id','desc',#product,.MADE.)
            prod_ref = _ref_id(args[2]) if len(args) > 2 else None
            pdfs[eid] = PdfFormation(eid, prod_ref)

        elif etype == "PRODUCT_DEFINITION":
            # ('id','desc',#formation,#context)
            form_ref = _ref_id(args[2]) if len(args) > 2 else None
            pdefs[eid] = ProductDef(eid, form_ref)

        elif etype == "NEXT_ASSEMBLY_USAGE_OCCURRENCE":
            # ('id','name','desc',#relating_pd,#related_pd)
            occ_id_text = _unquote(args[0]) if len(args) > 0 else None
            occ_name = _unquote(args[1]) if len(args) > 1 else None
            relating_pd = _ref_id(args[3]) if len(args) > 3 else None
            related_pd = _ref_id(args[4]) if len(args) > 4 else None
            naous.append(NAUO(eid, occ_id_text, occ_name, relating_pd, related_pd))

    # 2) Resolve pd -> product name chain
    def pd_to_product(pd_id: Optional[int]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Returns:
          (definition_label, product_name, product_id_text)
        """
        if pd_id is None:
            return (None, None, None)
        pd = pdefs.get(pd_id)
        if not pd:
            return (f"PD#{pd_id}", None, None)
        pdf = pdfs.get(pd.formation_id) if pd.formation_id else None
        prod = products.get(pdf.product_id) if (pdf and pdf.product_id) else None

        definition_label = f"PD#{pd_id}"
        product_name = prod.name if prod else None
        product_id_text = prod.id_text if prod else None
        return (definition_label, product_name, product_id_text)

    # 3) Build adjacency from NAUO
    children_by_parent: Dict[int, List[NAUO]] = {}
    all_child_pds = set()
    all_parent_pds = set()

    for n in naous:
        if n.relating_pd:
            all_parent_pds.add(n.relating_pd)
        if n.related_pd:
            all_child_pds.add(n.related_pd)
        if n.relating_pd is not None:
            children_by_parent.setdefault(n.relating_pd, []).append(n)

    # root PDs are those that are parents but never appear as a child
    roots = sorted([pd for pd in all_parent_pds if pd not in all_child_pds]) or sorted(list(all_parent_pds))

    # 4) Traverse and build tree paths
    rows: List[dict] = []

    def walk(parent_pd: int, prefix: str, depth: int):
        for edge in children_by_parent.get(parent_pd, []):
            _, parent_prod_name, parent_prod_id = pd_to_product(edge.relating_pd)
            _, child_prod_name, child_prod_id = pd_to_product(edge.related_pd)

            # choose the best “human” name we can see
            parent_best = _prefer_name(parent_prod_name, parent_prod_id, f"PD#{edge.relating_pd}")
            child_best = _prefer_name(child_prod_name, child_prod_id, edge.occ_name, edge.occ_id_text, f"PD#{edge.related_pd}")

            tree_path = f"{prefix}/{child_best}" if prefix else str(child_best)

            # leaf: child has no further children
            is_leaf = (edge.related_pd not in children_by_parent)

            rows.append({
                "naou_id": edge.naou_id,
                "depth": depth,
                "tree_path": tree_path,
                "is_leaf": is_leaf,

                "parent_pd": edge.relating_pd,
                "child_pd": edge.related_pd,

                "occ_id_text": edge.occ_id_text,
                "occ_name": edge.occ_name,

                "parent_product_name": parent_prod_name,
                "parent_product_id": parent_prod_id,
                "parent_best_name": parent_best,

                "child_product_name": child_prod_name,
                "child_product_id": child_prod_id,
                "child_best_name": child_best,
            })

            if edge.related_pd is not None and edge.related_pd in children_by_parent:
                walk(edge.related_pd, tree_path, depth + 1)

    for r in roots:
        root_def, root_prod_name, root_prod_id = pd_to_product(r)
        root_best = _prefer_name(root_prod_name, root_prod_id, root_def, f"PD#{r}")
        walk(r, str(root_best), 1)

    df_tree = pd.DataFrame(rows)

    # 5) BOM: count only leaf occurrences by best-name, plus definition id
    if df_tree.empty:
        df_bom = pd.DataFrame(columns=["child_best_name", "child_pd", "qty"])
    else:
        df_leaf = df_tree[df_tree["is_leaf"] == True].copy()  # noqa: E712
        df_bom = (
            df_leaf.groupby(["child_best_name", "child_pd"], dropna=False)
                  .size()
                  .reset_index(name="qty")
                  .sort_values(["qty", "child_best_name"], ascending=[False, True])
                  .reset_index(drop=True)
        )

    # 6) Optional CSV outputs
    if csv_tree_out:
        Path(csv_tree_out).parent.mkdir(parents=True, exist_ok=True)
        df_tree.to_csv(csv_tree_out, index=False)

    if csv_bom_out:
        Path(csv_bom_out).parent.mkdir(parents=True, exist_ok=True)
        df_bom.to_csv(csv_bom_out, index=False)

    return df_tree, df_bom
