"""Build a workspace from real open data: ``python -m app.open_data EMAIL ["District name"]``.

Downloads only the area it needs, needs an internet connection and takes a minute or two.
Thresholds and pairwise judgments come from one published Ghanaian study, cited in SOURCE.
Criteria without a usable open dataset or a published judgment are switched off, not filled in.
"""
from __future__ import annotations

import json
import math
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.features import shapes
from rasterio.merge import merge
from rasterio.vrt import WarpedVRT
from scipy import ndimage
from shapely.geometry import LineString, Point, Polygon, shape
from shapely.ops import polygonize, unary_union
from sqlalchemy import select

AGENT = "ecosite-open-data/1.0"
OVERPASS = "https://overpass-api.de/api/interpreter"
WORLDPOP = "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/maxar_v1/GHA/gha_ppp_2020_UNadj_constrained.tif"
MARGIN_M = 5000  # features just outside the district still count towards distances
SOURCE = ("Ga South Municipality study, Heliyon 5(10), 2019 (PMC6812205), Table 1, which cites the Ghana Landfill Guidelines "
          "(EPA Ghana, 2002). Read from the paper, not from the guidelines, so check it against the original.")
OSM = ("OpenStreetMap contributors, through the Overpass API", "ODbL 1.0")
HIGHWAYS = ["motorway", "trunk", "primary", "secondary"]
FEEDER = ["tertiary", "unclassified"]


def _classes(*rows):
    return {"method": "classes", "classes": [{"min": a, "max": b, "score": s} for a, b, s in rows]}


def percent(p: float) -> float:
    """Slope in percent to degrees."""
    return round(math.degrees(math.atan(p / 100)), 3)


# The paper scores 1, 2, 3 (unsuitable, suitable, most suitable). Here that is 1, 3, 5.
SCALE = " Its three classes, unsuitable, suitable and most suitable, are scored 1, 3 and 5."
SOURCED = {
    "settlement_distance": {
        "standardisation": _classes((None, 1000, 1), (1000, 2000, 3), (2000, None, 5)), "exclusion": {"op": "lt", "value": 500},
        "justification": SOURCE + SCALE + " The villages and hamlets row is applied to every settlement because it is the stricter "
                         "one near homes. Land within 500 m, the minimum for urban centres, is excluded."},
    "water_distance": {
        "standardisation": _classes((None, 300, 1), (300, 1000, 3), (1000, None, 5)), "exclusion": {"op": "lt", "value": 300},
        "justification": SOURCE + SCALE + " Land within 300 m is excluded."},
    "slope": {
        "direction": "custom",
        "standardisation": _classes((None, percent(2), 1), (percent(2), percent(10), 5), (percent(10), percent(15), 3), (percent(15), None, 1)),
        "exclusion": {"op": "gt", "value": percent(15)},
        "justification": SOURCE + SCALE + " Limits of 2%, 10% and 15% are converted to degrees. Land above 15% is excluded. "
                         "Flat land below 2% scores 1 but is not excluded, because drainage can be engineered."},
    "road_distance": {
        "name": "Distance from feeder roads", "direction": "custom",
        "standardisation": _classes((None, 100, 1), (100, 1000, 5), (1000, None, 3)), "exclusion": {"op": "lt", "value": 100},
        "justification": SOURCE + SCALE + " Land within 100 m is excluded. Feeder roads are OpenStreetMap tertiary and unclassified roads."},
}
HIGHWAY = {
    "code": "highway_distance", "name": "Distance from highways", "category": "socioeconomic", "dataset_category": "roads", "unit": "m",
    "description": "Close enough to serve, but not beside a main road.", "derivation": "distance", "criterion_type": "cost",
    "direction": "custom", "sort_order": 9, "justification_status": "literature", "is_active": True, "attribute": None,
    "standardisation": _classes((None, 500, 1), (500, 2000, 5), (2000, 20000, 3), (20000, None, 1)), "exclusion": {"op": "lt", "value": 500},
    "justification": SOURCE + SCALE + " Land within 500 m is excluded. Highways are OpenStreetMap motorway to secondary roads."}
LANDCOVER = {
    "criterion_type": "constraint", "standardisation": None, "exclusion": {"op": "in", "value": ["50", "80", "90", "95"]},
    "justification": "Built-up land, water, wetland and mangrove cannot hold a landfill. This is a project assumption, not a cited threshold."}
PROTECTED = {"justification": "Mapped forest reserves and protected areas are excluded. This is a project assumption. OpenStreetMap may miss "
                              "reserves, so confirm the boundaries with the Forestry Commission."}
OFF = {
    "soil": "Switched off: the cited study has no judgment for soil. The dataset is loaded. Switch this on once experts have scored and compared it.",
    "population": "Switched off: the cited study has no judgment for population. The dataset is loaded. Switch this on once experts have compared it.",
    "groundwater": "Switched off: no open vulnerability map is detailed enough for one district. Ask the Water Resources Commission or CSIR.",
    "flood": "Switched off: no open flood map was loaded. Ask NADMO or the Water Resources Commission. Wetlands are already excluded.",
    "elevation": "Switched off: slope already covers terrain, and no cited threshold supports elevation.",
    "accessibility": "Switched off: distance to roads already covers access, and no travel-time dataset was loaded.",
}
CODES = ["settlement_distance", "water_distance", "slope", "highway_distance", "road_distance"]
# The paper's judgments for these five criteria, row by row above the diagonal.
JUDGMENTS = [3, 5, 4, 7, 5, 5, 7, 2, 3, 2]
EXPERT_SOURCE = ("Pairwise judgments published in the Ga South Municipality study, Heliyon 5(10), 2019 (PMC6812205), Table 3, for the five "
                 "criteria used here. They were made for another municipality. Replace them with judgments from your own experts.")


# Downloads -----------------------------------------------------------------
def overpass(query: str, tries: int = 3) -> list[dict]:
    body = urllib.parse.urlencode({"data": f"[out:json][timeout:120];({query});out geom;"}).encode()
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(OVERPASS, body, {"User-Agent": AGENT}), timeout=150) as r:
                answer = json.load(r)
            if "remark" in answer:  # Overpass reports a timeout this way, with partial data
                raise OSError(answer["remark"])
            return answer["elements"]
        except OSError:
            if k == tries - 1:
                raise
    return []


def osm_geometry(e: dict, area: bool):
    """Turn one Overpass element into a geometry, or None if it is incomplete."""
    def line(points):
        return LineString([(p["lon"], p["lat"]) for p in points if p])
    if e["type"] == "node":
        return Point(e["lon"], e["lat"])
    if e["type"] == "way":
        g = [p for p in e.get("geometry", []) if p]
        if area and len(g) > 3 and g[0] == g[-1]:
            return Polygon(line(g)).buffer(0)
        return line(g) if len(g) > 1 else None
    rings = {role: unary_union(list(polygonize(unary_union([line(m["geometry"]) for m in e.get("members", [])
                                                            if m["type"] == "way" and (m["role"] or "outer") == role
                                                            and len(m.get("geometry") or []) > 1] or [LineString()]))))
             for role in ("outer", "inner")}
    found = rings["outer"].difference(rings["inner"])
    return None if found.is_empty else found


def osm_frame(elements: list[dict], area: bool) -> gpd.GeoDataFrame:
    rows = [(e.get("tags", {}).get("name", ""), f"{e['type']}/{e['id']}", osm_geometry(e, area)) for e in elements]
    rows = [r for r in rows if r[2] is not None and not r[2].is_empty]
    return gpd.GeoDataFrame({"name": [r[0] for r in rows], "osm_id": [r[1] for r in rows]}, geometry=[r[2] for r in rows], crs=4326)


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
    region = series.to_crs(series.estimate_utm_crs()).buffer(MARGIN_M).to_crs(4326).iloc[0]
    bounds = region.bounds
    x0, y0, x1, y1 = bounds
    box = f"({y0:.5f},{x0:.5f},{y1:.5f},{x1:.5f})"
    ground = math.cos(math.radians((y0 + y1) / 2)) * 111.32 * 110.6  # km2 in one square degree
    out = []

    def raster(name, data, t, nodata=None):
        with rasterio.open(folder / name, "w", driver="GTiff", width=data.shape[1], height=data.shape[0], count=1, dtype=data.dtype, crs=4326,
                           transform=t, nodata=nodata, compress="deflate") as dst:
            dst.write(data, 1)
        return folder / name

    def vector(name, frame):
        frame = frame[frame.intersects(region)]
        if frame.empty:
            return None
        frame.to_file(folder / name, driver="GeoJSON")
        return folder / name

    def polygons(mask, t):
        return gpd.GeoSeries([shape(g) for g, _ in shapes(mask.astype("uint8"), mask=mask, transform=t)], crs=4326).make_valid()

    def add(use, category, path, name, source, attribute=None):
        if path is None:
            say(f"  none found in this area: {name}")
        else:
            out.append({"use": use, "category": category, "path": path, "name": name, "data_source": source[0], "licence": source[1], "attribute": attribute})

    say("Downloading from OpenStreetMap, ESA, Copernicus, WorldPop and ISRIC")
    roads = lambda kinds: overpass(f'way["highway"~"^({"|".join(kinds)})(_link)?$"]{box};')
    jobs = {
        "osm": lambda: (overpass(f'way["waterway"~"^(river|stream|canal)$"]{box};nwr["natural"="water"]{box};'), roads(HIGHWAYS), roads(FEEDER),
                        overpass(f'wr["boundary"~"^(protected_area|national_park)$"]{box};wr["leisure"="nature_reserve"]{box};')),
        "cover": lambda: read_tiles([f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{a}{b}_Map.tif"
                                     for a, b in tiles(bounds, 3)], bounds),
        "dem": lambda: read_tiles([f"https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif" for n in
                                   (f"Copernicus_DSM_COG_10_{a}_00_{b}_00_DEM" for a, b in tiles(bounds, 1))], bounds),
        "people": lambda: read_tiles([fetch(WORLDPOP, folder / "worldpop_ghana.tif")], bounds),
        "soil": lambda: [read_soil(n, bounds) for n in ("sand", "silt", "clay")],
    }

    def run(job):  # rasterio settings belong to one thread
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_USERAGENT=AGENT, GDAL_HTTP_MAX_RETRY=3, GDAL_HTTP_TIMEOUT=60):
            return job()
    with ThreadPoolExecutor(len(jobs)) as pool:
        got = dict(zip(jobs, pool.map(run, jobs.values())))

    water, main, feeder, reserves = got["osm"]
    add("water_distance", "water", vector("water.geojson", osm_frame(water, True)), "Rivers, streams and water bodies", OSM)
    add("highway_distance", "roads", vector("highways.geojson", osm_frame(main, False)), "Highways (motorway to secondary)", OSM)
    add("road_distance", "roads", vector("feeder_roads.geojson", osm_frame(feeder, False)), "Feeder roads (tertiary and unclassified)", OSM)
    protected = osm_frame(reserves, True)
    add("protected", "protected", vector("protected.geojson", protected[protected.geom_type.isin(["Polygon", "MultiPolygon"])]), "Protected areas and forest reserves", OSM)

    cover, t = got["cover"]
    esa = ("ESA WorldCover 10 m 2021 v200. Contains modified Copernicus Sentinel data (2021) processed by the ESA WorldCover consortium", "CC BY 4.0")
    add("landcover", "landcover", raster("landcover.tif", cover, t, 0), "Land cover 2021", esa)
    blocks = polygons(settlements(cover, abs(t.a * t.e) * ground * 100), t)
    add("settlement_distance", "settlements", vector("settlements.geojson", gpd.GeoDataFrame({"name": [f"Built-up block {i + 1}" for i in range(len(blocks))]}, geometry=blocks, crs=4326)),
        "Settlements (built-up blocks of 1 ha or more)", ("Derived from " + esa[0], esa[1]))
    dem, t = got["dem"]
    dlr = (("Copernicus DEM GLO-30, a surface model that includes trees and buildings. (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH "
            "2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved"), "Copernicus DEM licence, free with attribution")
    add("slope", "elevation", raster("elevation.tif", dem.astype("float32"), t), "Elevation (surface model, 30 m)", dlr)
    people, t = got["people"]
    people = np.where(people < 0, np.nan, people)
    add("population", "population", raster("population.tif", density(people, abs(t.a * t.e) * ground), t), "Population density 2020 (1 km average)",
        ("WorldPop 2020, UN-adjusted, constrained, doi:10.5258/SOTON/WP00683, averaged over about 1 km", "CC BY 4.0"))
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
            db.add(WorkspaceCriterion(workspace_id=ws.id, **HIGHWAY))
            db.flush()
            rows = {c.code: c for c in db.scalars(select(WorkspaceCriterion).where(WorkspaceCriterion.workspace_id == ws.id))}
            changes = {k: {**v, "justification_status": "literature"} for k, v in SOURCED.items()}
            changes |= {"landcover": LANDCOVER, "protected": PROTECTED}
            changes |= {k: {"justification": v, "is_active": False} for k, v in OFF.items()}
            for code, values in changes.items():
                for k, v in values.items():
                    if code in rows:
                        setattr(rows[code], k, v)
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
            if "protected" not in loaded and "protected" in rows:
                rows["protected"].is_active = False
                rows["protected"].justification = "Switched off: OpenStreetMap maps no protected area here. Confirm with the Forestry Commission."
            matrix = ahp.build_matrix(len(CODES), JUDGMENTS).tolist()
            result = ahp.calculate(matrix)
            db.add(AHPConfiguration(workspace_id=ws.id, created_by=user.id, name="Published judgments (Ga South study)", criteria_codes=CODES,
                                    matrix=matrix, method="eigenvector", results=result.to_dict(), expert_source=EXPERT_SOURCE))
            for code, weight in zip(CODES, result.weights):
                rows[code].weight = weight
            db.commit()
            missing = [c for c in CODES if c not in loaded]
            say(f"Created '{ws.name}'. Consistency ratio {result.consistency_ratio:.3f}.")
            if missing:
                say("These weighted criteria still need a dataset: " + ", ".join(missing))
            return ws.id


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit('Usage: python -m app.open_data EMAIL ["District name"]')
    create_workspace(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else "Ejisu Municipal")
