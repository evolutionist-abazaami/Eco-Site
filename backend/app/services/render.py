"""Raster images for the web map (EPSG:3857 PNG) and shared colour ramps."""
from __future__ import annotations

import io

import numpy as np
import rasterio
from matplotlib import colormaps
from matplotlib.colors import LinearSegmentedColormap, to_rgb
from PIL import Image
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform

from ..engine.mcda import CLASSES

SCORE_RAMP = LinearSegmentedColormap.from_list("score", ["#D9622F", "#F3C552", "#A9CF8F", "#45A583", "#0B5A40"])
RAMPS = {"score": SCORE_RAMP, "difference": colormaps["RdBu"], "instability": colormaps["Purples"],
         "generic": colormaps["viridis"]}
MAX_SIZE = 1400


def png(data: np.ndarray, src_transform, src_crs, ramp: str, vmin: float = 0, vmax: float = 1) -> tuple[bytes, list]:
    """Return (PNG, [[lon, lat] x 4]) with corners ordered as MapLibre expects."""
    h, w = data.shape
    bounds = rasterio.transform.array_bounds(h, w, src_transform)
    t, tw, th = calculate_default_transform(src_crs, "EPSG:3857", w, h, *bounds)
    scale = max(1.0, max(tw, th) / MAX_SIZE)
    t, tw, th = t @ t.scale(scale), max(1, round(tw / scale)), max(1, round(th / scale))
    out = np.full((th, tw), np.nan, "float32")
    discrete = ramp in ("classes", "categories")
    reproject(data.astype("float32"), out, src_transform=src_transform, src_crs=src_crs, src_nodata=np.nan,
              dst_transform=t, dst_crs="EPSG:3857", dst_nodata=np.nan,
              resampling=Resampling.nearest if discrete or scale == 1 else Resampling.average)
    ok = np.isfinite(out)
    rgba = np.zeros((th, tw, 4), "uint8")
    if ramp == "classes":
        for code, (_, _, color) in CLASSES.items():
            rgba[ok & (out == code)] = [*(int(c * 255) for c in to_rgb(color)), 255]
    elif ramp == "categories":
        cmap = colormaps["tab20"]
        for k, v in enumerate(np.unique(out[ok])):
            rgba[ok & (out == v)] = [int(c * 255) for c in cmap(k % 20)]
    else:
        norm = np.clip((out - vmin) / ((vmax - vmin) or 1), 0, 1)
        rgba[ok] = (RAMPS[ramp](norm[ok]) * 255).astype("uint8")
    buf = io.BytesIO()
    Image.fromarray(rgba).save(buf, "PNG")
    west, south, east, north = rasterio.transform.array_bounds(th, tw, t)
    lon, lat = transform("EPSG:3857", "EPSG:4326", [west, east, east, west], [north, north, south, south])
    return buf.getvalue(), [[x, y] for x, y in zip(lon, lat)]
