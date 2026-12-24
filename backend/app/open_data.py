"""Build a workspace from real open data: ``python -m app.open_data EMAIL ["District name"]``.

Needs an internet connection, downloads about 130 MB and takes a few minutes.
Scoring thresholds and pairwise judgments come from one published Ghanaian study (SOURCE) and the
other exclusion rules from World Bank guidance; both are cited in services/defaults.py.
Criteria without a usable open dataset or a published judgment are switched off, not filled in.
"""
from __future__ import annotations

import heapq
import math
import shutil
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.features import shapes
from rasterio.merge import merge
from rasterio.vrt import WarpedVRT
from scipy import ndimage
from shapely import line_merge, unary_union
from shapely.geometry import LineString, shape
from sqlalchemy import select

from .services.defaults import SCALE, SOURCE, WORLD_BANK, classes

AGENT = "ecosite-open-data/1.0"
GEOFABRIK = "https://download.geofabrik.de/africa/ghana-latest.osm.pbf"  # the whole country, updated daily
WORLDPOP = "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/maxar_v1/GHA/gha_ppp_2020_UNadj_constrained.tif"
MARGIN_M = 5000  # features just outside the district still count towards distances
TOWN_MARGIN_M = 11_000  # the study's urban-centre rule reaches 10 km
ROAD_MARGIN_M = 20_000  # and its highway rule 20 km
AIRPORT_MARGIN_M = 60_000
URBAN_PEOPLE = 5000  # Ghana Statistical Service: a locality of 5,000 people or more is urban
FLOOD = "https://data.source.coop/nlebovits/jrc-glofas/depth-rp100/{0}/{0}_RP100_depth.tif"
FLOOD_TILES = {("N10", "W010"): "ID110_N20_W10", ("N00", "W010"): "ID111_N10_W10", ("N00", "E000"): "ID118_N10_W0", ("N10", "E000"): "ID117_N20_W0"}
OSM = ("OpenStreetMap contributors, Ghana extract by Geofabrik", "ODbL 1.0")
HIGHWAYS = ["motorway", "trunk", "primary", "secondary"]
FEEDER = ["tertiary", "unclassified"]
STREAM_KM2 = 10  # HydroRIVERS also counts a river from an upstream area of 10 km2
RAILWAYS = ["rail", "narrow_gauge", "disused", "abandoned"]
OSM_LAYERS = {  # what to read from each layer of the extract
    "points": "place IN ('village', 'hamlet', 'isolated_dwelling') OR other_tags LIKE '%\"aeroway\"=>\"aerodrome\"%'",
    "lines": f"highway IN {(*HIGHWAYS, *(h + '_link' for h in HIGHWAYS), *FEEDER)} OR waterway IN ('river', 'stream', 'canal') OR railway IN {tuple(RAILWAYS)}",
    "multipolygons": "\"natural\" = 'water' OR boundary IN ('protected_area', 'national_park') OR leisure = 'nature_reserve' OR aeroway = 'aerodrome'",
}


def _extra(code, name, category, dataset_category, description, rule, exclusion, note, order):
    """A criterion of the study that the standard list does not have."""
    return {"code": code, "name": name, "category": category, "dataset_category": dataset_category, "unit": "m", "description": description,
            "derivation": "distance", "criterion_type": "benefit" if dataset_category == "other" else "cost", "direction": "custom", "sort_order": order,
            "justification_status": "literature", "is_active": True, "attribute": None, "standardisation": rule, "exclusion": exclusion,
            "justification": SOURCE + SCALE + " " + note}


EXTRA = [
    _extra("urban_distance", "Distance from urban centres", "geographical", "settlements", "Near enough to collect waste cheaply, but not beside a town.",
           classes((None, 500, 1), (500, 3000, 5), (3000, 10000, 3), (10000, None, 1)), {"op": "lt", "value": 500},
           "Land within 500 m is excluded. A built-up block counts as urban when WorldPop places 5,000 people or more in it, the "
           "Ghana Statistical Service definition of an urban locality.", 8),
    _extra("highway_distance", "Distance from highways", "socioeconomic", "roads", "Close enough to serve, but not beside a main road.",
           classes((None, 500, 1), (500, 2000, 5), (2000, 20000, 3), (20000, None, 1)), {"op": "lt", "value": 500},
           "Land within 500 m is excluded. Highways are OpenStreetMap motorway to secondary roads.", 9),
    _extra("railway_distance", "Distance from railways", "socioeconomic", "other", "Keeps the facility clear of railway land.",
           classes((None, 1000, 1), (1000, 2000, 3), (2000, None, 5)), None,
           "Land within 1,000 m scores 1 but is not excluded, because much of the network is out of use. Disused lines are included.", 10),
]
SETTLEMENTS = {"name": "Distance from villages and hamlets"}
ROADS = {"name": "Distance from feeder roads",
         "justification": SOURCE + SCALE + " Land within 100 m is excluded. Feeder roads are OpenStreetMap tertiary and unclassified roads."}
LANDCOVER = {
    "criterion_type": "constraint", "standardisation": None, "exclusion": {"op": "in", "value": ["50", "80", "90", "95"]}, "justification_status": "literature",
    "justification": WORLD_BANK + "No environmentally significant wetlands inside the site. Built-up land and open water are also excluded, because "
                                  "a landfill cannot be built there."}
FLOOD_NOTE = (" Here that is the modelled 100-year river flood plus all land seen under water by satellite since 1984. The model covers only larger "
              "rivers and is not an official flood map, so ask NADMO or the Water Resources Commission about small streams.")
OFF = {
    "soil": "Switched off: the cited study has no judgment for soil, so it has no weight. The dataset is loaded. A study of Sunyani "
            "(doi:10.4236/gep.2020.811005) prefers clayey soil. Switch this on once experts have scored and compared it.",
    "population": "Switched off: distance from towns and villages already covers people. The dataset is loaded, and it defines which towns are urban.",
    "groundwater": "Switched off: no open vulnerability map is detailed enough for one district. Ask the Water Resources Commission or CSIR. "
                   "The World Bank guidance asks for wells at least 500 m away and at least 1.5 m above the seasonal high water table.",
    "elevation": "Switched off: slope already covers terrain, and no cited threshold supports elevation.",
    "accessibility": "Switched off: distance to roads already covers access, and no travel-time dataset was loaded.",
}
NONE_FOUND = {
    "protected": "Switched off: OpenStreetMap maps no protected area here, which does not prove that there is none. Forest reserves can be missing, so get their boundaries from the Forestry Commission.",
    "railway_distance": "Switched off: OpenStreetMap maps no railway in or near this district.",
    "airport_distance": "Switched off: OpenStreetMap maps no airport within 60 km. Confirm with the Ghana Civil Aviation Authority.",
    "urban_distance": "Switched off: no urban centre was found within 11 km.",
    "flood": "Switched off: no flood-prone land is mapped here. Ask NADMO or the Water Resources Commission.",
}
CODES = ["urban_distance", "settlement_distance", "water_distance", "slope", "highway_distance", "road_distance", "railway_distance"]
CONSTRAINTS = ["landcover", "protected", "flood", "airport_distance"]
# The paper's judgments (Table 3) for these criteria, row by row above the diagonal. Its other two, geology and
# faults, are left out: open maps at 1:5 million show each district as one rock unit, so they cannot separate sites.
JUDGMENTS = [3, 3, 5, 6, 6, 8,  3, 5, 4, 7, 8,  5, 5, 7, 7,  2, 3, 3,  2, 2,  1]


def judgments(codes: list[str]) -> list[list[float]]:
    """The study's comparison matrix for the criteria that have data."""
    from .engine.ahp import build_matrix
    full, keep = build_matrix(len(CODES), JUDGMENTS), [CODES.index(c) for c in codes]
    return full[keep][:, keep].tolist()


EXPERT_SOURCE = ("Pairwise judgments published in the Ga South Municipality study, Heliyon 5(10), 2019 (PMC6812205), Table 3, for the "
                 "criteria used here. They were made for another municipality. Replace them with judgments from your own experts.")


# Downloads -----------------------------------------------------------------
def read_osm(path: Path, bounds) -> dict[str, gpd.GeoDataFrame]:
    """The features this module uses, by layer of the extract."""
    def layer(name):
        return gpd.read_file(path, layer=name, where=OSM_LAYERS[name], bbox=tuple(bounds)).to_crs(4326)
    with ThreadPoolExecutor(len(OSM_LAYERS)) as pool:
        return dict(zip(OSM_LAYERS, pool.map(layer, OSM_LAYERS)))


def features(frame: gpd.GeoDataFrame, keep) -> gpd.GeoDataFrame:
    """Selected features with only their name and OpenStreetMap number."""
    ids = frame.osm_id if "osm_way_id" not in frame else frame.osm_id.fillna(frame.osm_way_id)
    out = gpd.GeoDataFrame({"name": frame.name.fillna(""), "osm_id": ids}, geometry=frame.geometry.make_valid(), crs=4326)
    return out[keep].reset_index(drop=True)


def tiles(bounds, size: int) -> list[tuple[str, str]]:
    """South-west corners of the tiles that cover the bounds, such as ('N06', 'W003')."""
    x0, y0, x1, y1 = bounds
    corner = lambda v: math.floor(v / size) * size
    return [(f"{'N' if y >= 0 else 'S'}{abs(y):02d}", f"{'E' if x >= 0 else 'W'}{abs(x):03d}")
            for y in range(corner(y0), corner(y1) + 1, size) for x in range(corner(x0), corner(x1) + 1, size)]


def fetch(url: str, path: Path) -> str:
    """Download a whole file, for servers that cannot send parts of one."""
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r, path.open("wb") as out:
        shutil.copyfileobj(r, out)
    return str(path)


def read_tiles(urls: list[str], bounds) -> tuple[np.ndarray, Affine]:
    sources = [rasterio.open(u) for u in urls]
    try:
        data, transform = merge(sources, bounds=bounds)
    finally:
        for s in sources:
            s.close()
    return data[0], transform


def read_soil(name: str, bounds) -> tuple[np.ndarray, Affine]:
    x0, y0, x1, y1 = bounds
    res = 1 / 480  # about 230 m, close to the source's 250 m
    w, h = math.ceil((x1 - x0) / res), math.ceil((y1 - y0) / res)
    t = Affine(res, 0, x0, 0, -res, y1)
    url = f"https://files.isric.org/soilgrids/latest/data/{name}/{name}_60-100cm_mean.vrt"
    with rasterio.open(url) as src, WarpedVRT(src, crs="EPSG:4326", transform=t, width=w, height=h, resampling=Resampling.nearest) as v:
        return v.read(1, masked=True).astype("float32").filled(np.nan) / 10, t


# Derived layers --------------------------------------------------------------
def settlements(cover: np.ndarray, cell_ha: float, min_ha: float = 1) -> np.ndarray:
    """Built-up blocks of at least ``min_ha``. Opening removes roads, which WorldCover also calls built-up."""
    built = ndimage.binary_opening(ndimage.binary_closing(cover == 50, iterations=1), np.ones((3, 3)))
    labels, n = ndimage.label(built, np.ones((3, 3)))
    if not n:
        return built
    big = np.bincount(labels.ravel()) * cell_ha >= min_ha
    big[0] = False
    return big[labels]


def urban_labels(labels: np.ndarray, t: Affine, people: np.ndarray, pt: Affine, least: float = URBAN_PEOPLE) -> set[int]:
    """Numbers of the built-up blocks that hold at least ``least`` people. Both rasters share one CRS."""
    rows, cols = np.nonzero(np.nan_to_num(people) > 0)
    total = np.zeros(labels.max() + 1)
    # Each population cell is larger than a land-cover cell, so look at 5 x 5 points inside it.
    hit = np.zeros(len(rows), dtype=labels.dtype)
    for dy in (0.1, 0.3, 0.5, 0.7, 0.9):
        for dx in (0.1, 0.3, 0.5, 0.7, 0.9):
            x, y = pt.c + (cols + dx) * pt.a, pt.f + (rows + dy) * pt.e
            i, j = ((y - t.f) / t.e).astype(int), ((x - t.c) / t.a).astype(int)
            ok = (i >= 0) & (j >= 0) & (i < labels.shape[0]) & (j < labels.shape[1])
            hit[ok] = np.maximum(hit[ok], labels[i[ok], j[ok]])
    np.add.at(total, hit, people[rows, cols])
    total[0] = 0
    return set(np.nonzero(total >= least)[0].tolist())


def drainage(dem: np.ndarray, t: Affine, cell_km2: float, least_km2: float = STREAM_KM2, block: int = 3) -> list[LineString]:
    """Lines where at least ``least_km2`` of land drains through a point, traced over the elevation averaged to about 90 m.

    Cells are visited from the edge of the map inwards, always taking the lowest one reached so far (priority flood),
    so each cell drains to the neighbour that reached it and hollows fill up instead of trapping water.
    """
    h, w = (n // block for n in dem.shape)
    z = dem[:h * block, :w * block].reshape(h, block, w, block).mean((1, 3)).ravel().tolist()
    to, order = [-2] * (h * w), []
    queue = [(z[k], k) for k in range(h * w) if k < w or k >= (h - 1) * w or k % w in (0, w - 1)]
    for _, k in queue:
        to[k] = -1
    heapq.heapify(queue)
    while queue:
        level, k = heapq.heappop(queue)
        order.append(k)
        i, j = divmod(k, w)
        for a in range(max(i - 1, 0), min(i + 2, h)):
            for b in range(max(j - 1, 0), min(j + 2, w)):
                n = a * w + b
                if to[n] == -2:
                    to[n] = k
                    heapq.heappush(queue, (max(z[n], level), n))
    area = [cell_km2 * block * block] * (h * w)
    for k in reversed(order):
        if to[k] >= 0:
            area[to[k]] += area[k]
    centre = lambda k: (t.c + (k % w + 0.5) * block * t.a, t.f + (k // w + 0.5) * block * t.e)
    lines = unary_union([LineString([centre(k), centre(to[k])]) for k in order if to[k] >= 0 and area[k] >= least_km2])
    merged = lines if lines.is_empty or lines.geom_type == "LineString" else line_merge(lines)
    return [] if merged.is_empty else list(getattr(merged, "geoms", [merged]))


def usda_texture(sand: float, silt: float, clay: float) -> str:
    """USDA texture class from percentages."""
    if silt + 1.5 * clay < 15:
        return "Sand"
    if silt + 2 * clay < 30:
        return "Loamy sand"
    if (7 <= clay < 20 and sand > 52) or (clay < 7 and silt < 50):
        return "Sandy loam"
    if clay < 27 and silt >= 50:
        return "Silt" if silt >= 80 and clay < 12 else "Silt loam"
    if clay < 27 and 28 <= silt < 50 and sand <= 52:
        return "Loam"
    if clay < 35 and silt < 28 and sand > 45:
        return "Sandy clay loam"
    if clay < 40 and sand <= 20:
        return "Silty clay loam"
    if clay < 40 and sand <= 45:
        return "Clay loam"
    if clay >= 35 and sand > 45:
        return "Sandy clay"
    return "Silty clay" if silt >= 40 else "Clay"


def density(people: np.ndarray, cell_km2: float, cells: int = 11) -> np.ndarray:
    """People per km2, averaged over a window of about 1 km. Unpopulated cells count as zero."""
    mean = ndimage.uniform_filter(np.nan_to_num(people).astype("float64"), cells, mode="nearest")
    return (np.maximum(mean, 0) / cell_km2).astype("float32")  # rounding can leave tiny negative values


def build(area, folder: Path, say=print) -> list[dict]:
    """Download every layer for ``area`` (EPSG:4326) into ``folder`` and describe each one."""
    series = gpd.GeoSeries([area], crs=4326)
    metric = series.to_crs(series.estimate_utm_crs())

    def around(metres):
        return metric.buffer(metres).to_crs(4326).iloc[0]

    region, towns = around(MARGIN_M), around(TOWN_MARGIN_M)
    bounds, wide = region.bounds, towns.bounds
    ground = math.cos(math.radians((bounds[1] + bounds[3]) / 2)) * 111.32 * 110.6  # km2 in one square degree
    out = []

    def raster(name, data, t, nodata=None):
        with rasterio.open(folder / name, "w", driver="GTiff", width=data.shape[1], height=data.shape[0], count=1, dtype=data.dtype, crs=4326,
                           transform=t, nodata=nodata, compress="deflate") as dst:
            dst.write(data, 1)
        return folder / name

    def vector(name, frame, within=region):
        frame = frame[frame.intersects(within)]
        if frame.empty:
            return None
        frame.to_file(folder / name, driver="GeoJSON")
        return folder / name

    def polygons(mask, t):
        return gpd.GeoSeries([shape(g) for g, _ in shapes(mask.astype("uint8"), mask=mask, transform=t)], crs=4326).make_valid()

    def named(prefix, geometry):
        return gpd.GeoDataFrame({"name": [f"{prefix} {i + 1}" for i in range(len(geometry))]}, geometry=list(geometry), crs=4326)

    def add(use, category, path, name, source, attribute=None):
        if path is None:
            say(f"  none found in this area: {name}")
        else:
            out.append({"use": use, "category": category, "path": path, "name": name, "data_source": source[0], "licence": source[1], "attribute": attribute})

    say("Downloading from OpenStreetMap, ESA, Copernicus, the Joint Research Centre, WorldPop and ISRIC")
    seen = lambda a, b: f"https://storage.googleapis.com/global-surface-water/downloads2021/extent/extent_{int(b[1:])}{b[0]}_{int(a[1:]) + 10}Nv1_4_2021.tif"
    jobs = {
        "osm": lambda: read_osm(fetch(GEOFABRIK, folder / "ghana.osm.pbf"), around(AIRPORT_MARGIN_M).bounds),
        "cover": lambda: read_tiles([f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{a}{b}_Map.tif"
                                     for a, b in tiles(wide, 3)], wide),
        "dem": lambda: read_tiles([f"https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif" for n in
                                   (f"Copernicus_DSM_COG_10_{a}_00_{b}_00_DEM" for a, b in tiles(bounds, 1))], bounds),
        "people": lambda: read_tiles([fetch(WORLDPOP, folder / "worldpop_ghana.tif")], wide),
        "soil": lambda: [read_soil(n, bounds) for n in ("sand", "silt", "clay")],
        "flood": lambda: read_tiles([FLOOD.format(FLOOD_TILES[k]) for k in tiles(bounds, 10)], bounds),
        "seen": lambda: read_tiles([seen(a, b) for a, b in tiles(bounds, 10)], bounds),
    }

    def run(job):  # rasterio settings belong to one thread
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_USERAGENT=AGENT, GDAL_HTTP_MAX_RETRY=3, GDAL_HTTP_TIMEOUT=60):
            return job()
    with ThreadPoolExecutor(len(jobs)) as pool:
        got = dict(zip(jobs, pool.map(run, jobs.values())))

    points, lines, areas = (got["osm"][k] for k in OSM_LAYERS)
    coded = lambda f: f.other_tags.str.contains('"(?:iata|icao)"=>', na=False)
    airports = [features(points, coded(points) & points.other_tags.str.contains('"aeroway"=>"aerodrome"', na=False)),
                features(areas, coded(areas) & (areas["aeroway"] == "aerodrome"))]
    jrc = ("Global Surface Water 1984-2021, EC JRC/Google (Pekel et al., 2016, doi:10.1038/nature20584)", "Copernicus, free with attribution")
    gsw, t = got["seen"]
    under = gsw == 1
    labels, _ = ndimage.label(under, np.ones((3, 3)))
    ponds = (np.bincount(labels.ravel()) * abs(t.a * t.e) * ground * 100 >= 1)
    ponds[0] = False
    water = [features(lines, lines.waterway.notna()), features(areas, areas["natural"] == "water")]
    dem, dem_t = got["dem"]
    streams = named("Modelled stream", drainage(dem, dem_t, abs(dem_t.a * dem_t.e) * ground))
    mapped = pd.concat(water).to_crs(metric.crs).buffer(300).union_all()  # where a river is mapped, the map is more exact
    streams = streams.to_crs(metric.crs).difference(mapped).to_crs(4326)
    streams = named("Modelled stream", streams[~streams.is_empty])
    lakes = pd.concat([*water, streams, named("Seen under water", polygons(ponds[labels], t))], ignore_index=True)
    add("water_distance", "water", vector("water.geojson", lakes), "Rivers, streams and water bodies", (OSM[0] + "; water bodies of 1 ha or more from " + jrc[0] + "; streams draining 10 km2 or more, modelled from Copernicus DEM GLO-30", OSM[1] + "; " + jrc[1]))
    depth, ft = got["flood"]
    flooded = pd.concat([named("Modelled 100-year flood", polygons(depth > 0, ft)), named("Seen under water", polygons(under, t))], ignore_index=True)
    add("flood", "flood", vector("flood.geojson", flooded), "Flood-prone land",
        ("Global river flood hazard maps v2.1, 100-year return period, 90 m (Dottori et al., European Commission JRC, via source.coop); " + jrc[0], "CC BY 4.0; " + jrc[1]))
    add("highway_distance", "roads", vector("highways.geojson", features(lines, lines.highway.str.removesuffix("_link").isin(HIGHWAYS)), around(ROAD_MARGIN_M)), "Highways (motorway to secondary)", OSM)
    add("road_distance", "roads", vector("feeder_roads.geojson", features(lines, lines.highway.isin(FEEDER))), "Feeder roads (tertiary and unclassified)", OSM)
    add("railway_distance", "other", vector("railways.geojson", features(lines, lines.railway.isin(RAILWAYS))), "Railways, including disused lines", OSM)
    add("airport_distance", "airport", vector("airports.geojson", pd.concat(airports, ignore_index=True), around(AIRPORT_MARGIN_M)), "Airports with an IATA or ICAO code", OSM)
    add("protected", "protected", vector("protected.geojson", features(areas, areas["boundary"].isin(["protected_area", "national_park"]) | (areas["leisure"] == "nature_reserve"))), "Protected areas and forest reserves", OSM)

    cover, t = got["cover"]
    esa = ("ESA WorldCover 10 m 2021 v200. Contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium", "CC BY 4.0")
    pop = ("WorldPop 2020, UN-adjusted, constrained, doi:10.5258/SOTON/WP00683", "CC BY 4.0")
    people, pt = got["people"]
    people = np.where(people < 0, np.nan, people)
    labels, n = ndimage.label(settlements(cover, abs(t.a * t.e) * ground * 100), np.ones((3, 3)))
    is_urban = np.isin(np.arange(n + 1), list(urban_labels(labels, t, people, pt)))
    add("urban_distance", "settlements", vector("urban.geojson", named("Urban centre", polygons(is_urban[labels], t)), towns),
        "Urban centres (5,000 people or more)", ("Derived from " + esa[0] + " and " + pop[0], esa[1]))
    is_village = ~is_urban
    is_village[0] = False
    villages = named("Built-up block", polygons(is_village[labels], t))
    points = features(points, points.place.notna())
    points = points[points.within(region)]
    known = gpd.GeoSeries(list(villages.geometry) + list(polygons(is_urban[labels], t)), crs=4326).to_crs(metric.crs)
    if len(points):  # a named place without a mapped block nearby is a small settlement the land cover missed
        points = points[points.to_crs(metric.crs).distance(known.union_all()) > 200] if len(known) else points
    villages = pd.concat([villages, points], ignore_index=True)
    add("settlement_distance", "settlements", vector("settlements.geojson", villages), "Villages and hamlets",
        ("Built-up blocks of 1 ha or more, derived from " + esa[0] + "; smaller named places from " + OSM[0], esa[1] + "; " + OSM[1]))
    x, y = ~t * (bounds[0], bounds[3])
    x2, y2 = ~t * (bounds[2], bounds[1])
    i, j, i2, j2 = max(0, int(y)), max(0, int(x)), math.ceil(y2), math.ceil(x2)
    add("landcover", "landcover", raster("landcover.tif", cover[i:i2, j:j2], t @ Affine.translation(j, i), 0), "Land cover 2021", esa)
    dlr = (("Copernicus DEM GLO-30, a surface model that includes trees and buildings. (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH "
            "2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved"), "Copernicus DEM licence, free with attribution")
    add("slope", "elevation", raster("elevation.tif", dem.astype("float32"), dem_t), "Elevation (surface model, 30 m)", dlr)
    add("population", "population", raster("population.tif", density(people, abs(pt.a * pt.e) * ground), pt), "Population density 2020 (1 km average)",
        (pop[0] + ", averaged over about 1 km", pop[1]))
    (sand, t), (silt, _), (clay, _) = got["soil"]
    ok = np.isfinite(sand + silt + clay)
    names = np.full(sand.shape, "", dtype=object)
    names[ok] = [usda_texture(*v) for v in zip(sand[ok], silt[ok], clay[ok])]
    kinds = sorted(set(names[ok]))
    codes = np.array([[kinds.index(n) + 1 if n else 0 for n in row] for row in names], dtype="uint8")
    found = [(shape(g), kinds[int(v) - 1]) for g, v in shapes(codes, mask=codes > 0, transform=t)]
    add("soil", "soil", vector("soil.geojson", gpd.GeoDataFrame({"texture": [k for _, k in found]}, geometry=[g for g, _ in found], crs=4326)), "Soil texture, 60-100 cm",
        ("ISRIC SoilGrids 2.0 modelled sand, silt and clay (250 m), classed with the USDA texture triangle", "CC BY 4.0"), "texture")
    return out


# Workspace -------------------------------------------------------------------
def create_workspace(email: str, district: str, say=print):
    from .db import AHPConfiguration, Dataset, Profile, WorkspaceCriterion, session_for
    from .engine import ahp
    from .routers import workspaces as w
    from .routers.datasets import create_dataset, process
    from .schemas import WorkspaceIn

    matches = [f for f in w.boundaries().values() if f["properties"]["country"] == "Ghana" and district.lower() in f["properties"]["name"].lower()]
    exact = [f for f in matches if f["properties"]["name"].lower() == district.lower()]
    if len(exact or matches) != 1:
        raise SystemExit("Name one district. Matches: " + (", ".join(sorted(f["properties"]["name"] for f in matches)) or "none"))
    feature = (exact or matches)[0]
    props = feature["properties"]
    with session_for(None) as db:
        user = db.scalar(select(Profile).where(Profile.email == email.strip().lower(), Profile.is_active))
    if user is None or user.role == "viewer":
        raise SystemExit("No active analyst account has this email. Register it in the app first.")
    with tempfile.TemporaryDirectory() as tmp:
        layers = build(shape(feature["geometry"]), Path(tmp), say)  # before any database write, so a failed download leaves nothing behind
        with session_for(user.id) as db:
            ws = w.create(db, user, WorkspaceIn(
                name=f"{props['name']}: open data", region=props["region"], municipality=props["name"],
                description="Built from open data. Thresholds and weights come from a published study of another Ghanaian municipality. "
                            "Verify the data in the field and replace the judgments with your own before relying on any result."))
            ws.study_area = w.to_multipolygon(shape(feature["geometry"]))
            ws.study_area_source = f"{props['name']}, geoBoundaries (CC BY 4.0)"
            db.add_all(WorkspaceCriterion(workspace_id=ws.id, **row) for row in EXTRA)
            db.flush()
            rows = {c.code: c for c in db.scalars(select(WorkspaceCriterion).where(WorkspaceCriterion.workspace_id == ws.id))}
            changes = {"settlement_distance": SETTLEMENTS, "road_distance": ROADS, "landcover": LANDCOVER}
            changes |= {k: {"justification": v, "is_active": False, "justification_status": "illustrative"} for k, v in OFF.items()}
            for code, values in changes.items():
                for k, v in values.items():
                    setattr(rows[code], k, v)
            rows["flood"].justification += FLOOD_NOTE
            db.commit()
            loaded = set()
            for layer in layers:
                with layer["path"].open("rb") as f:
                    d = create_dataset(db, ws.id, user.id, f, layer["path"].name, name=layer["name"], category=layer["category"],
                                       data_source=layer["data_source"], licence=layer["licence"])
                process(d.id, user.id, attribute=layer["attribute"], repair=True)
                db.expire_all()
                d = db.get(Dataset, d.id)
                say(f"  {d.status}: {d.name}")
                if d.status == "ready":
                    rows[layer["use"]].dataset_id = d.id
                    loaded.add(layer["use"])
            for code, why in NONE_FOUND.items():
                if code not in loaded:
                    rows[code].is_active, rows[code].justification, rows[code].justification_status = False, why, "illustrative"
            used = [c for c in CODES if rows[c].is_active]
            matrix = judgments(used)
            result = ahp.calculate(matrix)
            db.add(AHPConfiguration(workspace_id=ws.id, created_by=user.id, name="Published judgments (Ga South study)", criteria_codes=used,
                                    matrix=matrix, method="eigenvector", results=result.to_dict(), expert_source=EXPERT_SOURCE))
            for code, weight in zip(used, result.weights):
                rows[code].weight = weight
            db.commit()
            missing = [c for c in used if c not in loaded]
            say(f"Created '{ws.name}'. Consistency ratio {result.consistency_ratio:.3f}.")
            if missing:
                say("These weighted criteria still need a dataset: " + ", ".join(missing))
            return ws.id


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit('Usage: python -m app.open_data EMAIL ["District name"]')
    create_workspace(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else "Ejisu Municipal")
