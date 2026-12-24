"""Draw the website's terrain and example map from real files.

``python scripts/landing_assets.py "Ejisu Municipal" classes.tif elevation.tif statistics.json ../frontend``
Inputs: an analysis's classes.tif, the elevation dataset used for it, and its statistics.
Writes public/ejisu-classes.png (pixel value = class code x 40) and src/lib/districts/ejisu.json.
"""
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from contourpy import contour_generator
from rasterio.features import shapes
from rasterio.warp import Resampling, reproject
from scipy.ndimage import gaussian_filter
from shapely.geometry import LineString, shape
from shapely.ops import unary_union

name = sys.argv[1]
slug = name.split()[0].lower()
classes_tif, elevation_tif, statistics, frontend = map(Path, sys.argv[2:])
MARGIN, STEP, WIDTH = 4200, 60, 1000  # metres around the district, contour grid, drawing width
stats = json.loads(statistics.read_text())

with rasterio.open(classes_tif) as src:
    classes, crs, t = src.read(1), src.crs, src.transform
inside = classes != 255
rows, cols = np.where(inside)
classes = classes[rows.min():rows.max() + 1, cols.min():cols.max() + 1]
west, north = t @ (cols.min(), rows.min())
east, south = t @ (cols.max() + 1, rows.max() + 1)
X0, Y1 = west - MARGIN, north + MARGIN
w, h = int((east - west + 2 * MARGIN) / STEP), int((north - south + 2 * MARGIN) / STEP)
k = WIDTH / (w * STEP)

grid = np.zeros((h, w), "float32")
with rasterio.open(elevation_tif) as src:
    reproject(rasterio.band(src, 1), grid, dst_transform=rasterio.Affine(STEP, 0, X0, 0, -STEP, Y1), dst_crs=crs, resampling=Resampling.average)
grid = gaussian_filter(grid, 4)


def draw(points) -> str:
    return "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in points)


minor, major = [], []
generator = contour_generator(z=grid)
for level in range(100, 701, 20):
    for line in generator.lines(level):
        path = LineString(line * STEP * k).simplify(0.9) if len(line) > 14 else None
        if path is not None and path.length > 40:
            (major if level % 100 == 0 else minor).append(draw(path.coords))

mask = (classes != 255).astype("uint8")
outline = unary_union([shape(g) for g, _ in shapes(mask, mask=mask == 1, transform=rasterio.Affine(t.a, 0, west, 0, t.e, north))])
outline = max(getattr(outline, "geoms", [outline]), key=lambda g: g.area).simplify(60)
place = lambda x, y: ((x - X0) * k, (Y1 - y) * k)

with rasterio.open(frontend / f"public/{slug}-classes.png", "w", driver="PNG", width=classes.shape[1], height=classes.shape[0], count=1, dtype="uint8") as dst:
    dst.write(np.where(classes == 255, 255, classes * 40).astype("uint8"), 1)
(frontend / f"src/lib/districts/{slug}.json").write_text(json.dumps({
    "name": name, "slug": slug, "width": WIDTH, "height": round(h * STEP * k), "minor": "".join(minor), "major": "".join(major),
    "outline": draw(place(x, y) for x, y in outline.exterior.coords) + "Z",
    "image": [round(v, 1) for v in (*place(west, north), (east - west) * k, (north - south) * k)],
    "date": stats["date"], "area_km2": stats["stats"]["total"]["km2"],
    "classes": [{f: c[f] for f in ("code", "km2", "percent")} for c in stats["stats"]["classes"]]}, separators=(",", ":")), encoding="utf-8")
