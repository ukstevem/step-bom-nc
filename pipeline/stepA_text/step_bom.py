# pipeline/stepA_text/step_bom.py
# Builds:
#  - occurrences.csv (simple tree paths)
#  - definitions.csv
#  - bom.csv (leaf counts by ProductDefinition)
#
# IMPORTANT: We do NOT try to solve placements/transforms here.
# This is purely "names + counts" from NAUO/ProductDefinition links.

from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Set
from pathlib import Path
import pandas as pd

from .step_entities import (
    iter_step_entities,
    split_top_level_args,
    tok_ref_id,
    tok_str,
)

@dataclass(frozen=True)
class DefInfo:
    pd_id: int
    product_name: str

def _load_products(step_path: str) -> Dict[int, str]:
    # PRODUCT(eid) -> best name
    out: Dict[int, str] = {}
    for ent in iter_step_entities(step_path):
        if ent.etype != "PRODUCT":
            continue
        a = split_top_level_args(ent.args)
        # PRODUCT('id','name','description',...)
        pid = tok_str(a[0]) if len(a) > 0 else ""
        name = tok_str(a[1]) if len(a) > 1 else ""
        # fallback: use id if name blank (common exporter behaviour)
        best = (name or pid or "").strip()
        out[ent.eid] = best
    return out

def _load_pdf_to_product(step_path: str) -> Dict[int, int]:
    # PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE(eid) -> product(eid)
    out: Dict[int, int] = {}
    for ent in iter_step_entities(step_path):
        if ent.etype != "PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE":
            continue
        a = split_top_level_args(ent.args)
        # ('id','desc',#product, ...)
        if len(a) < 3:
            continue
        prod = tok_ref_id(a[2])
        if prod is not None:
            out[ent.eid] = prod
    return out

def _load_pd_to_pdf(step_path: str) -> Dict[int, int]:
    # PRODUCT_DEFINITION(eid) -> pdf(eid)
    out: Dict[int, int] = {}
    for ent in iter_step_entities(step_path):
        if ent.etype != "PRODUCT_DEFINITION":
            continue
        a = split_top_level_args(ent.args)
        # ('id','desc',#formation,#context)
        if len(a) < 3:
            continue
        pdf = tok_ref_id(a[2])
        if pdf is not None:
            out[ent.eid] = pdf
    return out

def _load_nauo_edges(step_path: str, pd_ids: Set[int]) -> List[Tuple[int, int, int]]:
    # Returns list of (nauo_eid, parent_pd, child_pd)
    edges: List[Tuple[int, int, int]] = []
    for ent in iter_step_entities(step_path):
        if ent.etype != "NEXT_ASSEMBLY_USAGE_OCCURRENCE":
            continue
        a = split_top_level_args(ent.args)

        # Robust: grab all #refs that are PD ids, keep first two
        refs: List[int] = []
        for tok in a:
            rid = tok_ref_id(tok)
            if rid is not None and rid in pd_ids:
                refs.append(rid)
            if len(refs) >= 2:
                break
        if len(refs) >= 2:
            edges.append((ent.eid, refs[0], refs[1]))
    return edges

def build_tables(step_path: str) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    products = _load_products(step_path)
    pdf2prod = _load_pdf_to_product(step_path)
    pd2pdf = _load_pd_to_pdf(step_path)

    pd_ids = set(pd2pdf.keys())

    # Build definitions (pd -> name)
    defs: Dict[int, DefInfo] = {}
    for pd_id, pdf_id in pd2pdf.items():
        prod_id = pdf2prod.get(pdf_id)
        name = products.get(prod_id, "") if prod_id is not None else ""
        defs[pd_id] = DefInfo(pd_id=pd_id, product_name=(name or "").strip())

    # NAUO edges (parent_pd -> child_pd)
    edges = _load_nauo_edges(step_path, pd_ids)

    parent_to_children: Dict[int, List[int]] = {}
    child_set: Set[int] = set()
    for _, p, c in edges:
        parent_to_children.setdefault(p, []).append(c)
        child_set.add(c)

    roots = [pd for pd in pd_ids if pd not in child_set]
    # If exporter produces no obvious roots, treat all parents as roots
    if not roots and parent_to_children:
        roots = sorted(parent_to_children.keys())

    # Build occurrences by DFS (tree_path is name-joined)
    occ_rows: List[dict] = []
    occ_id = 0

    def _name(pd_id: int) -> str:
        return defs.get(pd_id, DefInfo(pd_id, "")).product_name

    def _dfs(pd_id: int, parent_occ: Optional[int], depth: int, path: List[str]):
        nonlocal occ_id
        my_occ = occ_id
        occ_id += 1
        nm = _name(pd_id)
        my_path = path + ([nm] if nm else [])
        children = parent_to_children.get(pd_id, [])
        is_leaf = (len(children) == 0)

        occ_rows.append({
            "occ_id": my_occ,
            "parent_occ_id": parent_occ if parent_occ is not None else "",
            "depth": depth,
            "pd_id": pd_id,
            "product_name": nm,
            "tree_path": "/".join([p for p in my_path if p]),
            "is_leaf": bool(is_leaf),
        })
        for ch in children:
            _dfs(ch, my_occ, depth + 1, my_path)

    for r in sorted(roots):
        _dfs(r, None, 0, [])

    df_occ = pd.DataFrame(occ_rows)

    df_def = pd.DataFrame([{
        "pd_id": d.pd_id,
        "product_name": d.product_name
    } for d in defs.values()]).sort_values("pd_id")

    # BOM from leaf occurrences
    if not df_occ.empty:
        leaves = df_occ[df_occ["is_leaf"] == True].copy()
        df_bom = (
            leaves.groupby(["pd_id","product_name"], as_index=False)
                  .size()
                  .rename(columns={"size":"qty"})
                  .sort_values("qty", ascending=False)
        )
    else:
        df_bom = pd.DataFrame(columns=["pd_id","product_name","qty"])

    return df_occ, df_def, df_bom

def write_stepA_outputs(step_path: str, out_dir: str) -> Tuple[str, str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    df_occ, df_def, df_bom = build_tables(step_path)

    occ_csv = out / "occurrences.csv"
    def_csv = out / "definitions.csv"
    bom_csv = out / "bom.csv"

    df_occ.to_csv(occ_csv, index=False, encoding="utf-8")
    df_def.to_csv(def_csv, index=False, encoding="utf-8")
    df_bom.to_csv(bom_csv, index=False, encoding="utf-8")

    return str(occ_csv), str(def_csv), str(bom_csv)
