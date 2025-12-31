# step_tree_report.py
from __future__ import annotations

from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

import pandas as pd


# -----------------------------------------------------------------------------
# XCAF document creation (XCAF-only formats) + ShapeTool access
# -----------------------------------------------------------------------------

def _get_xcaf_app():
    try:
        from OCP.XCAFApp import XCAFApp_Application
    except Exception:
        from OCC.Core.XCAFApp import XCAFApp_Application  # type: ignore

    if hasattr(XCAFApp_Application, "GetApplication"):
        return XCAFApp_Application.GetApplication()
    if hasattr(XCAFApp_Application, "GetApplication_s"):
        return XCAFApp_Application.GetApplication_s()
    return XCAFApp_Application()


def _new_xcaf_document_xcaf_only() -> Tuple[object, str]:
    """
    Create an XCAF-capable document. Only tries XCAF formats.
    """
    try:
        from OCP.TDocStd import TDocStd_Document
        from OCP.TCollection import TCollection_ExtendedString
    except Exception:
        from OCC.Core.TDocStd import TDocStd_Document  # type: ignore
        from OCC.Core.TCollection import TCollection_ExtendedString  # type: ignore

    app = _get_xcaf_app()
    formats = ("MDTV-XCAF", "XmlXCAF", "BinXCAF")

    def _construct(fmt: str):
        try:
            return TDocStd_Document(fmt)
        except Exception:
            return TDocStd_Document(TCollection_ExtendedString(fmt))

    for fmt in formats:
        doc = _construct(fmt)
        try:
            app.NewDocument(fmt, doc)
        except Exception:
            try:
                app.NewDocument(TCollection_ExtendedString(fmt), doc)
            except Exception:
                pass

        # Validate doc.Main() exists
        try:
            _ = doc.Main()
            return doc, fmt
        except Exception:
            continue

    raise RuntimeError("Failed to create XCAF document using MDTV-XCAF/XmlXCAF/BinXCAF.")


def _get_shape_tool(doc):
    try:
        from OCP.XCAFDoc import XCAFDoc_DocumentTool
    except Exception:
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool  # type: ignore

    try:
        return XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    except AttributeError:
        return XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())


def _update_assemblies(shape_tool):
    try:
        shape_tool.UpdateAssemblies()
    except AttributeError:
        getattr(shape_tool, "UpdateAssemblies_s")()


# -----------------------------------------------------------------------------
# Safe bbox helpers (NO volume properties; avoids OCC hard-crashes)
# -----------------------------------------------------------------------------

def _bbox_info(shape) -> Optional[Dict[str, float]]:
    """
    Compute axis-aligned bounding box. Binding-aware:
      - If shape is OCP -> use OCP.BRepBndLib variants
      - If shape is pythonocc-core -> use OCC.Core.BRepBndLib.brepbndlib
    """
    if shape is None or shape.IsNull():
        return None

    shape_mod = type(shape).__module__  # e.g. "OCP.TopoDS" or "OCC.Core.TopoDS"

    # --- OCP path (must NOT fall back to OCC if we have an OCP shape) ---
    if "OCP" in shape_mod:
        from OCP.Bnd import Bnd_Box
        import OCP.BRepBndLib as ob  # module
        box = Bnd_Box()

        # Different OCP builds expose different callables. Try common ones.
        # 1) module-level "brepbndlib.Add"
        try:
            if hasattr(ob, "brepbndlib") and hasattr(ob.brepbndlib, "Add"):
                ob.brepbndlib.Add(shape, box)
            # 2) module-level "BRepBndLib.Add_s" or ".Add"
            elif hasattr(ob, "BRepBndLib") and hasattr(ob.BRepBndLib, "Add"):
                ob.BRepBndLib.Add(shape, box)
            elif hasattr(ob, "BRepBndLib") and hasattr(ob.BRepBndLib, "Add_s"):
                ob.BRepBndLib.Add_s(shape, box)
            # 3) raw wrapped function name (rare, but exists in some builds)
            elif hasattr(ob, "brepbndlib_Add"):
                ob.brepbndlib_Add(shape, box)
            else:
                raise AttributeError("No usable Add function found in OCP.BRepBndLib")
        except Exception as e:
            raise RuntimeError(f"OCP bbox add failed ({e}).") from e

        xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
        return {
            "bbox_xmin": float(xmin), "bbox_ymin": float(ymin), "bbox_zmin": float(zmin),
            "bbox_xmax": float(xmax), "bbox_ymax": float(ymax), "bbox_zmax": float(zmax),
            "bbox_x": float(xmax - xmin), "bbox_y": float(ymax - ymin), "bbox_z": float(zmax - zmin),
        }

    # --- pythonocc-core path ---
    from OCC.Core.Bnd import Bnd_Box  # type: ignore
    from OCC.Core.BRepBndLib import brepbndlib  # type: ignore
    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return {
        "bbox_xmin": float(xmin), "bbox_ymin": float(ymin), "bbox_zmin": float(zmin),
        "bbox_xmax": float(xmax), "bbox_ymax": float(ymax), "bbox_zmax": float(zmax),
        "bbox_x": float(xmax - xmin), "bbox_y": float(ymax - ymin), "bbox_z": float(zmax - zmin),
    }


def _label_name(lbl) -> str:
    """
    Read TDataStd_Name if present, else ''.
    """
    # OCP first
    try:
        from OCP.TDataStd import TDataStd_Name
        attr = TDataStd_Name()
        if lbl.FindAttribute(TDataStd_Name.GetID(), attr):
            ext = attr.Get()
            s = ext.ToExtString() if hasattr(ext, "ToExtString") else str(ext)
            return (s or "").strip()
        return ""
    except Exception:
        pass

    # pythonocc-core fallback
    try:
        from OCC.Core.TDataStd import TDataStd_Name  # type: ignore
        attr = TDataStd_Name()
        if lbl.FindAttribute(TDataStd_Name.GetID(), attr):
            ext = attr.Get()
            s = ext.ToExtString() if hasattr(ext, "ToExtString") else str(ext)
            return (s or "").strip()
    except Exception:
        pass

    return ""


# -----------------------------------------------------------------------------
# Public diagnostics
# -----------------------------------------------------------------------------

def stepcontrol_geometry_sanity(step_path: str | Path) -> Dict[str, Any]:
    """
    Control test: read STEP with STEPControl_Reader and compute ONLY bbox.
    This avoids native crashes in VolumeProperties on large/compound shapes.
    """
    step_path = Path(step_path)

    try:
        from OCP.STEPControl import STEPControl_Reader
        from OCP.IFSelect import IFSelect_RetDone
        occ_flavor = "OCP"
    except Exception:
        from OCC.Core.STEPControl import STEPControl_Reader  # type: ignore
        from OCC.Core.IFSelect import IFSelect_RetDone  # type: ignore
        occ_flavor = "pythonocc"

    rdr = STEPControl_Reader()
    if rdr.ReadFile(str(step_path)) != IFSelect_RetDone:
        raise RuntimeError(f"STEPControl_Reader.ReadFile failed: {step_path}")

    rdr.TransferRoots()
    shape = rdr.OneShape()

    info = {
        "occ_flavor": occ_flavor,
        "shape_is_null": bool(shape.IsNull()),
    }
    bb = _bbox_info(shape)
    if bb:
        info.update(bb)
    return info


def step_tree_xcaf_diagnostic(step_path: str | Path, csv_out: Optional[str | Path] = None) -> pd.DataFrame:
    """
    XCAF diagnostic that is bbox-only (safe).
    If XCAF is working, you should see:
      - multiple rows (tree nodes)
      - shape_is_null False for leaves with bbox
    """
    step_path = Path(step_path)
    step_file_bytes = step_path.stat().st_size

    # OCP first, pythonocc fallback
    try:
        from OCP.STEPCAFControl import STEPCAFControl_Reader
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.TDF import TDF_Label, TDF_LabelSequence
        from OCP.TopLoc import TopLoc_Location
        occ_flavor = "OCP"
    except Exception:
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader  # type: ignore
        from OCC.Core.IFSelect import IFSelect_RetDone  # type: ignore
        from OCC.Core.TDF import TDF_Label, TDF_LabelSequence  # type: ignore
        from OCC.Core.TopLoc import TopLoc_Location  # type: ignore
        occ_flavor = "pythonocc"

    doc, doc_format = _new_xcaf_document_xcaf_only()
    st = _get_shape_tool(doc)

    rdr = STEPCAFControl_Reader()
    for meth in ("SetNameMode", "SetColorMode", "SetLayerMode", "SetPropsMode"):
        fn = getattr(rdr, meth, None)
        if callable(fn):
            try:
                fn(True)
            except Exception:
                pass

    if rdr.ReadFile(str(step_path)) != IFSelect_RetDone:
        raise RuntimeError(f"STEPCAFControl_Reader.ReadFile failed: {step_path}")
    if not rdr.Transfer(doc):
        raise RuntimeError(f"STEPCAFControl_Reader.Transfer(doc) returned False: {step_path}")

    _update_assemblies(st)

    rows: List[Dict[str, Any]] = []

    def walk_def(def_lbl, parent_path: List[str], parent_loc, depth: int) -> None:
        def_name = _label_name(def_lbl)

        # label traits
        try:
            is_asm = bool(st.IsAssembly(def_lbl))
        except Exception:
            is_asm = False
        try:
            is_ref = bool(st.IsReference(def_lbl))
        except Exception:
            is_ref = False

        comps = TDF_LabelSequence()
        comp_len = 0
        if is_asm:
            try:
                st.GetComponents(def_lbl, comps)
                comp_len = comps.Length()
            except Exception:
                comp_len = 0

        # get shape on this label (often null for assemblies)
        shp = None
        try:
            shp = st.GetShape(def_lbl)
        except Exception:
            shp = None

        if shp is not None and (parent_loc is not None) and (not shp.IsNull()):
            shp = shp.Located(parent_loc)

        print("shape module:", type(shp).__module__, flush=True)
        bb = _bbox_info(shp)

        best = def_name or (parent_path[-1] if parent_path else "ROOT")
        path = "/".join(parent_path) if parent_path else best

        row = {
            "occ_flavor": occ_flavor,
            "doc_format": doc_format,
            "tree_path": path,
            "depth": depth,
            "definition_name": def_name,
            "best_name": best,
            "is_assembly": is_asm,
            "is_reference": is_ref,
            "components": comp_len,
            "shape_is_null": (shp is None) or shp.IsNull(),
            "step_file_bytes": step_file_bytes,
            "bbox_x": None, "bbox_y": None, "bbox_z": None,
            "bbox_xmin": None, "bbox_ymin": None, "bbox_zmin": None,
            "bbox_xmax": None, "bbox_ymax": None, "bbox_zmax": None,
        }
        if bb:
            row.update(bb)

        rows.append(row)

        # recurse occurrences if assembly
        if is_asm and comp_len > 0:
            for i in range(1, comps.Length() + 1):
                occ_lbl = comps.Value(i)

                # placement accumulate
                try:
                    occ_loc = st.GetLocation(occ_lbl)
                except Exception:
                    occ_loc = TopLoc_Location()
                gloc = occ_loc if parent_loc is None else parent_loc.Multiplied(occ_loc)

                # resolve reference -> definition
                ref_lbl = TDF_Label()
                try:
                    occ_is_ref = bool(st.IsReference(occ_lbl))
                except Exception:
                    occ_is_ref = False
                if occ_is_ref:
                    st.GetReferredShape(occ_lbl, ref_lbl)
                else:
                    ref_lbl = occ_lbl

                nm = _label_name(occ_lbl) or _label_name(ref_lbl) or f"OCC-{i:04d}"
                walk_def(ref_lbl, parent_path + [nm], gloc, depth + 1)

    free = TDF_LabelSequence()
    st.GetFreeShapes(free)

    for i in range(1, free.Length() + 1):
        root_lbl = free.Value(i)
        root_name = _label_name(root_lbl) or f"ROOT-{i:02d}"
        walk_def(root_lbl, [root_name], None, 0)

    df = pd.DataFrame(rows)

    if csv_out is not None:
        csv_out = Path(csv_out)
        csv_out.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(csv_out, index=False)

    return df
