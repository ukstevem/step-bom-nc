# pipeline/stepB_geom/geometry_inventory.py
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple
import hashlib

import pandas as pd


@dataclass(frozen=True)
class SigBins:
    bbox_mm: float = 0.1
    vol_mm3: float = 1.0


def _q(v: float, step: float) -> float:
    if step <= 0:
        return float(v)
    return round(float(v) / step) * step


def signature_from_geom(bx: float, by: float, bz: float, vol: float, bins: SigBins) -> str:
    dims = sorted([_q(bx, bins.bbox_mm), _q(by, bins.bbox_mm), _q(bz, bins.bbox_mm)], reverse=True)
    vq = _q(vol, bins.vol_mm3)
    key = (dims[0], dims[1], dims[2], vq)
    return hashlib.sha256(repr(key).encode("utf-8")).hexdigest()


def build_geometry_inventory(solids: List, *, bins: SigBins = SigBins()) -> tuple[pd.DataFrame, pd.DataFrame]:
    # Import OCC lazily so module import never kills the runner silently.
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.BRepGProp import brepgprop

    def bbox_xyz(shape) -> Tuple[float, float, float]:
        box = Bnd_Box()
        brepbndlib.Add(shape, box)
        xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
        return float(xmax - xmin), float(ymax - ymin), float(zmax - zmin)

    def volume(shape) -> float:
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    rows = []
    for i, s in enumerate(solids):
        bx, by, bz = bbox_xyz(s)
        vol = volume(s)
        sig = signature_from_geom(bx, by, bz, vol, bins)

        rows.append(
            {
                "solid_index": i,
                "sig_hash": sig,
                "bbox_x": bx,
                "bbox_y": by,
                "bbox_z": bz,
                "volume": vol,
            }
        )

    df_solids = pd.DataFrame(rows)

    df_bom = (
        df_solids.groupby("sig_hash", dropna=False)
        .size()
        .reset_index(name="qty")
        .sort_values(["qty", "sig_hash"], ascending=[False, True])
        .reset_index(drop=True)
    )

    return df_solids, df_bom
