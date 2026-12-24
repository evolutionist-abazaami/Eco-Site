"""SYNTHETIC demonstration layers for a real municipal boundary.

Generated from smoothed random noise with a fixed seed. They exist to exercise
the workflow and say nothing about real conditions in the municipality.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from affine import Affine
from rasterio.features import shapes
from scipy.ndimage import distance_transform_edt, gaussian_filter
from shapely.geometry import LineString, Point, shape
from shapely.geometry.base import BaseGeometry

WORKSPACE = "Demo — Municipal Waste Disposal Suitability Assessment"
DISTRICT = "Ejisu Municipal"
RES = 60
# Illustrative importance levels used to fill the demo comparison matrix.
IMPORTANCE = {"water_distance": 7, "groundwater": 6, "settlement_distance": 6, "soil": 4, "landcover": 4, "slope": 3,
              "road_distance": 3, "population": 3, "accessibility": 2, "elevation": 1}


def build(area: BaseGeometry, folder: Path, seed: int = 2024) -> list[dict]:
    """Write the layers into ``folder`` and describe each one."""
    rng = np.random.default_rng(seed)
    series = gpd.GeoSeries([area], crs=4326)
    crs = series.estimate_utm_crs()
    region = series.to_crs(crs).iloc[0].buffer(3000)
    west, south, east, north = region.bounds
    w, h = int((east - west) / RES), int((north - south) / RES)
    t = Affine(RES, 0, west, 0, -RES, north)

    def noise(sigma: float) -> np.ndarray:
        z = gaussian_filter(rng.standard_normal((h, w)), sigma)
        return (z - z.min()) / (z.max() - z.min())

    def raster(name: str, data: np.ndarray, dtype="float32", nodata=-9999) -> Path:
        path = folder / name
        with rasterio.open(path, "w", driver="GTiff", width=w, height=h, count=1, dtype=dtype, crs=crs, transform=t,
                           nodata=nodata, compress="deflate") as dst:
            dst.write(data.astype(dtype), 1)
        return path

    def vector(name: str, geoms: list, **columns) -> Path:
        path = folder / name
        frame = gpd.GeoDataFrame({"name": [f"Synthetic {name.split('.')[0]} {i + 1}" for i in range(len(geoms))], **columns},
                                 geometry=geoms, crs=crs).to_crs(4326)
        frame.to_file(path, driver="GeoJSON")
        return path

    def zones(mask: np.ndarray) -> list:
        return [shape(g).simplify(RES / 2) for g, _ in shapes(mask.astype("uint8"), mask=mask, transform=t)]

    def near(geoms: list) -> np.ndarray:
        hit = rasterio.features.rasterize([(g, 1) for g in geoms], (h, w), transform=t, all_touched=True)
        return distance_transform_edt(hit == 0) * RES

    def wander(horizontal: bool, at: float, swing: float) -> LineString:
        s = np.linspace(0, 1, 60)
        offset = at + swing * gaussian_filter(rng.standard_normal(60), 6) * 6
        x, y = (s, offset) if horizontal else (offset, s)
        return LineString(np.c_[west + np.clip(x, 0, 1) * (east - west), south + np.clip(y, 0, 1) * (north - south)])

    dem = 230 + 130 * noise(22) + 45 * noise(6)
    rivers = [wander(True, 0.3, 0.12), wander(False, 0.62, 0.12), wander(True, 0.8, 0.08)]
    roads = [wander(True, 0.52, 0.06), wander(False, 0.25, 0.06), wander(False, 0.75, 0.06), wander(True, 0.12, 0.05),
             wander(True, 0.9, 0.05)]
    towns = []
    for road in roads:
        for f in rng.uniform(0.05, 0.95, 4):
            p = road.interpolate(f, normalized=True)
            towns.append(Point(p.x + rng.normal(0, 250), p.y + rng.normal(0, 250)).buffer(rng.uniform(200, 800)))
    river_d, town_d, road_d = near(rivers), near(towns), near(roads)
    texture = np.digitize(noise(14), [0.3, 0.45, 0.6, 0.72])
    names = ["Sand", "Sandy loam", "Loam", "Clay loam", "Clay"]
    soil = [(shape(g), names[int(v)]) for g, v in shapes(texture.astype("uint8"), transform=t)]
    cover = np.choose(np.digitize(noise(7), [0.35, 0.5, 0.62, 0.72]), [10, 40, 20, 30, 60])
    cover[(river_d < 150) & (noise(4) > 0.55)] = 90
    cover[river_d < 60] = 80
    cover[town_d == 0] = 50
    reserve = noise(24) > 0.86
    flood = (river_d < 350) & (noise(8) > 0.4)
    airport = roads[0].interpolate(0.04, normalized=True).buffer(500)
    layers = [
        ("water", vector("rivers.geojson", rivers), "Rivers", None),
        ("roads", vector("roads.geojson", roads, road_class=["primary", "secondary", "secondary", "tertiary", "tertiary"]), "Roads", None),
        ("settlements", vector("settlements.geojson", towns), "Settlements", None),
        ("soil", vector("soil.geojson", [s[0] for s in soil], texture=[s[1] for s in soil]), "Soil texture", "texture"),
        ("protected", vector("reserve.geojson", zones(reserve)), "Protected areas", None),
        ("flood", vector("flood.geojson", zones(flood)), "Flood-prone areas", None),
        ("elevation", raster("elevation.tif", dem), "Elevation model", None),
        ("landcover", raster("landcover.tif", cover, "uint8", 0), "Land cover (WorldCover codes)", None),
        ("groundwater", raster("groundwater.tif", 1 + 4 * np.clip(0.7 * noise(16) + 0.4 * np.exp(-river_d / 1500), 0, 1)),
         "Groundwater vulnerability index", None),
        ("population", raster("population.tif", 40 + 2500 * np.exp(-town_d / 500) * (0.5 + noise(10))), "Population density", None),
        ("accessibility", raster("accessibility.tif", 3 + road_d / 160 + 6 * noise(12)), "Travel time", None),
        ("airport", vector("airport.geojson", [airport]), "Airport", None),
    ]
    return [{"category": c, "path": p, "name": f"[SYNTHETIC] {n}", "attribute": a} for c, p, n, a in layers]


def comparison_matrix(codes: list[str]) -> list[list[float]]:
    """Reciprocal matrix of rounded importance ratios for the demo."""
    from ..engine.ahp import build_matrix
    upper = []
    for i, a in enumerate(codes):
        for b in codes[i + 1:]:
            x, y = IMPORTANCE.get(a, 3), IMPORTANCE.get(b, 3)
            upper.append(float(round(x / y)) if x >= y else 1 / round(y / x))
    return build_matrix(len(codes), upper).tolist()
