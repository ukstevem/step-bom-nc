# step_geometry_inventory.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
import hashlib

import pandas as pd

from OCC.Core.Bnd import Bnd_Box
from OCC.Core.BRepBndLib import brepbndlib
from OCC.Core.GProp import GProp_GProps
from OCC.Core.BRepGProp import brepgprop


def _bbox_info(shape) -> Optional[Dict[str, float]]:
    if shape is None or shape.IsNull():
        return None
    try:
        box = Bnd_Box()
        brepbndlib.Add(shape, box)
        xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
        return {
            "bbox_xmin": float(xmin), "bbox_ymin": float(ymin), "bbox_zmin": float(zmin),
            "bbox_xmax": float(xmax), "bbox_ymax": float(ymax), "bbox_zmax": float(zmax),
            "bbox_dx": float(xmax - xmin),
            "bbox_dy": float(ymax - ymin),
            "bbox_dz": float(zmax - zmin),
            "bbox_cx": float((xmax + xmin) * 0.5),
            "bbox_cy": float((ymax + ymin) * 0.5),
            "bbox_cz": float((zmax + zmin) * 0.5),
        }
    except Exception:
        return None


def _volume_area_centroid(shape):
    # Never crash the run; return None if a property calc fails.
    try:
        props_vol = GProp_GProps()
        brepgprop.VolumeProperties(shape, props_vol)
        vol = float(props_vol.Mass())
        c = props_vol.CentreOfMass()
        centroid = (float(c.X()), float(c.Y()), float(c.Z()))
    except Exception:
        vol = None
        centroid = None

    try:
        props_area = GProp_GProps()
        brepgprop.SurfaceProperties(shape, props_area)
        area = float(props_area.Mass())
    except Exception:
        area = None

    return vol, area, centroid


def _q(v: float, step: float) -> float:
    return round(float(v) / float(step)) * float(step)


def make_signature(
    *,
    bbox_dx: float,
    bbox_dy: float,
    bbox_dz: float,
    volume: Optional[float],
    surface_area: Optional[float],
    step_mm: float = 0.1,
    vol_step: float = 10.0,
    area_step: float = 10.0,
) -> Tuple[Tuple[Any, ...], str]:
    dims = sorted([bbox_dx, bbox_dy, bbox_dz], reverse=True)
    dims_q = tuple(_q(d, step_mm) for d in dims)

    vol_q = None if volume is None else _q(volume, vol_step)
    area_q = None if surface_area is None else _q(surface_area, area_step)

    # IMPORTANT: version tag forces new hashes when you change signature logic
    key = ("SIG_V2_BBOX_VOL_AREA", dims_q, vol_q, area_q)

    h = hashlib.sha256(repr(key).encode("utf-8")).hexdigest()
    return key, h


@dataclass(frozen=True)
class InventoryOutputs:
    df_solids: pd.DataFrame
    df_bom_by_sig: pd.DataFrame


def step_geometry_inventory(
    step_path: str | Path,
    *,
    out_dir: str | Path = "out/stepB",
    bbox_step_mm: float = 0.1,
    vol_step: float = 10.0,
    limit: Optional[int] = None,
) -> InventoryOutputs:
    """
    Step B:
      - loads solids using existing STEPControl loader
      - computes bbox, centroid, volume/area (best-effort)
      - computes a coarse signature hash
      - writes:
          solids_geometry.csv
          bom_by_signature.csv
    """
    step_path = Path(step_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Import locally to avoid package import issues
    from step_loader import load_step_file

    solids = load_step_file(str(step_path))
    if limit is not None:
        solids = solids[: int(limit)]

    rows: List[Dict[str, Any]] = []
    for i, shp in enumerate(solids):
        bb = _bbox_info(shp)
        if bb is None:
            rows.append({"solid_index": i, "shape_is_null": True})
            continue

        vol, area, centroid = _volume_area_centroid(shp)

        sig_key, sig_hash = make_signature(
            bbox_dx=bb["bbox_dx"],
            bbox_dy=bb["bbox_dy"],
            bbox_dz=bb["bbox_dz"],
            volume=vol,
            surface_area=area,
            step_mm=bbox_step_mm,
            vol_step=vol_step,
            area_step=10.0,
        )

        cx, cy, cz = centroid if centroid is not None else (bb["bbox_cx"], bb["bbox_cy"], bb["bbox_cz"])

        rows.append({
            "solid_index": i,
            "shape_is_null": False,
            **bb,
            "centroid_x": cx,
            "centroid_y": cy,
            "centroid_z": cz,
            "volume": vol,
            "surface_area": area,
            "sig_key": repr(sig_key),
            "sig_hash": sig_hash,
        })

    df_solids = pd.DataFrame(rows)

    # BOM by signature (dedupe geometry)
    df_ok = df_solids[df_solids.get("shape_is_null", False) == False].copy()  # noqa: E712
    if df_ok.empty:
        df_bom = pd.DataFrame(columns=["sig_hash", "qty"])
    else:
        # representative metrics: take first item in each signature bucket
        first = (
            df_ok.sort_values("solid_index")
                .groupby("sig_hash", dropna=False)
                .first()
                .reset_index()
        )
        qty = (
            df_ok.groupby("sig_hash", dropna=False)
                .size()
                .reset_index(name="qty")
        )
        df_bom = qty.merge(
            first[["sig_hash", "bbox_dx", "bbox_dy", "bbox_dz", "volume"]],
            on="sig_hash",
            how="left",
        ).sort_values("qty", ascending=False).reset_index(drop=True)

    df_solids.to_csv(out_dir / "solids_geometry.csv", index=False)
    df_bom.to_csv(out_dir / "bom_by_signature.csv", index=False)

    return InventoryOutputs(df_solids=df_solids, df_bom_by_sig=df_bom)
