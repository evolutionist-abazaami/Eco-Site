import geopandas as gpd
import numpy as np
import pytest
import rasterio
from affine import Affine
from pyproj import Transformer
from shapely.geometry import LineString, Point, box
from shapely.ops import transform as shp_transform

from app.engine import grid as g
from app.engine import mcda, sensitivity
from app.engine.candidates import extract
from app.engine.pipeline import Criterion, run

UTM = "EPSG:32630"
X, Y = 650_000, 740_000  # near Kumasi
AREA_M = box(X, Y, X + 4000, Y + 3000)


def to_ll(geom):
    return shp_transform(Transformer.from_crs(UTM, 4326, always_xy=True).transform, geom)


AREA = to_ll(AREA_M)


def write_raster(path, data, transform, crs=UTM, nodata=-9999):
    with rasterio.open(path, "w", driver="GTiff", height=data.shape[0], width=data.shape[1], count=1,
                       dtype="float32", crs=crs, transform=transform, nodata=nodata) as dst:
        dst.write(data.astype("float32"), 1)
    return str(path)


def test_grid_crs_and_area():
    grid = g.make_grid(AREA, 50)
    assert grid.crs.to_epsg() == 32630
    assert grid.cell_area_m2 == 2500
    assert grid.mask.sum() * grid.cell_area_m2 == pytest.approx(12e6, rel=0.02)
    assert grid.study_area_m2 == pytest.approx(12e6, rel=1e-3)


def test_grid_limits():
    with pytest.raises(g.EngineError, match="coarser"):
        g.make_grid(box(-3, 5, 1, 11), 10)
    with pytest.raises(g.EngineError):
        g.make_grid(AREA, 0)


def test_raster_alignment_and_reprojection(tmp_path):
    """A gradient stored in EPSG:4326 lands on the right UTM cells."""
    res = 0.0005
    west, south, east, north = AREA.buffer(0.02).bounds
    t = Affine(res, 0, west, 0, -res, north)
    h, w = int((north - south) / res), int((east - west) / res)
    lon = west + (np.arange(w) + 0.5) * res
    path = write_raster(tmp_path / "r.tif", np.tile(lon * 1000, (h, 1)), t, "EPSG:4326")
    grid = g.make_grid(AREA, 50)
    out = g.load_raster(path, grid)
    assert out.shape == grid.shape
    r, c = 30, 40
    x, y = grid.transform * (c + 0.5, r + 0.5)
    expected = Transformer.from_crs(UTM, 4326, always_xy=True).transform(x, y)[0] * 1000
    assert out[r, c] == pytest.approx(expected, abs=0.1)


def test_raster_nodata_becomes_nan(tmp_path):
    data = np.full((80, 100), 7.0)
    data[:, :50] = -9999
    path = write_raster(tmp_path / "r.tif", data, Affine(50, 0, X - 500, 0, -50, Y + 3500))
    grid = g.make_grid(AREA, 50)
    out = g.load_raster(path, grid)
    assert np.isnan(out[30, 5]) and out[30, -5] == 7


def test_distance_in_metres():
    grid = g.make_grid(AREA, 50, 500)
    road = gpd.GeoDataFrame(geometry=[LineString([(X + 2025, Y - 400), (X + 2025, Y + 3400)])], crs=UTM)
    d = g.distance(road, grid)
    col = int((X + 3025 - grid.transform.c) / 50)
    assert d[40, col] == pytest.approx(1000, abs=50)


def test_distance_without_features_is_an_error():
    with pytest.raises(g.EngineError, match="No features"):
        g.distance(gpd.GeoDataFrame(geometry=[], crs=UTM), g.make_grid(AREA, 50))


def test_distance_counts_features_beyond_the_grid(tmp_path):
    grid = g.make_grid(AREA, 50)
    west, south, _, north = grid.bounds
    y = (south + north) / 2
    path = tmp_path / "far.gpkg"
    gpd.GeoDataFrame(geometry=[Point(west - 4000, y)], crs=UTM).to_file(path)
    row, col = grid.height // 2, 10
    want = 4000 + 10.5 * 50
    assert g.distance_to(path, grid, 6000)[row, col] == pytest.approx(want, abs=60)  # seen by looking further
    assert g.distance_to(path, grid, 0)[row, col] == pytest.approx(want, abs=60)     # far away, interpolated
    assert g.distance_to(path, grid, 0).shape == grid.shape


def test_slope_of_a_plane():
    dem = np.tile(np.arange(20) * 10.0, (20, 1))  # rises 10 m every 10 m
    s = g.slope_degrees(dem, 10)
    assert np.allclose(s[1:-1, 1:-1], 45)
    assert np.isnan(s[0, 0])


CLASSES = {"method": "classes", "classes": [
    {"min": None, "max": 100, "score": 1}, {"min": 100, "max": 500, "score": 3},
    {"min": 500, "max": None, "score": 5}]}


def test_reclassification_boundaries_and_nodata():
    out = mcda.standardise(np.array([0, 99.9, 100, 499, 500, np.nan]), CLASSES, "higher_better")
    assert np.array_equal(out, [1, 1, 3, 3, 5, np.nan], equal_nan=True)


def test_direction_is_enforced_and_applied():
    with pytest.raises(g.EngineError, match="lower-is-better"):
        mcda.standardise(np.array([1.0]), CLASSES, "lower_better")
    v, spec = np.array([-5, 0, 50, 100, 200.0]), {"method": "linear", "min": 0, "max": 100}
    assert mcda.standardise(v, spec, "higher_better").tolist() == [1, 1, 3, 5, 5]
    assert mcda.standardise(v, spec, "lower_better").tolist() == [5, 5, 3, 1, 1]


def test_categorical_labels():
    out = mcda.standardise(np.array([0, 1, 2.0]), {"method": "categorical", "scores": {"clay": 5, "sand": 1}},
                           "custom", ["clay", "loam", "sand"])
    assert np.array_equal(out, [5, np.nan, 1], equal_nan=True)


def test_weighted_overlay_by_hand():
    a, b = np.array([5.0, 1, np.nan]), np.array([1.0, 3, 5])
    assert np.allclose(mcda.weighted_overlay([a, b], [0.75, 0.25]), [4, 1.5, np.nan], equal_nan=True)
    assert np.allclose(mcda.weighted_overlay([a, b], [3, 1]), [4, 1.5, np.nan], equal_nan=True)


def test_exclusion_overrides_score_and_nodata():
    score = np.array([5.0, 5, np.nan, np.nan, 4, 1.99])
    exc = np.array([True, False, True, False, False, False])
    mask = np.array([True, True, True, True, True, True])
    assert mcda.classify(score, exc, mask).tolist() == [0, 4, 0, 255, 4, 1]


def test_exclusion_rules():
    v = np.array([1, 2, 3, np.nan])
    assert mcda.exclusion_mask(v, {"op": "lt", "value": 2}).tolist() == [True, False, False, False]
    assert mcda.exclusion_mask(v, {"op": "gte", "value": 2}).tolist() == [False, True, True, False]
    assert mcda.exclusion_mask(v, {"op": "in", "value": ["3"]}).tolist() == [False, False, True, False]


def test_area_statistics():
    classes = np.array([[4, 4, 3], [0, 1, 255]], dtype="uint8")
    s = mcda.area_statistics(classes, np.ones((2, 3), bool), 10_000)
    by = {r["key"]: r for r in s["classes"]}
    assert by["highly_suitable"]["hectares"] == 2 and by["highly_suitable"]["km2"] == 0.02
    assert sum(r["percent"] for r in s["classes"]) + s["nodata"]["percent"] == pytest.approx(100)


def test_candidates_ignore_single_pixels():
    grid = g.make_grid(AREA, 50)
    classes = np.ones(grid.shape, "uint8")
    classes[10, 10] = 4
    classes[20:30, 20:30] = 4
    classes[40:44, 40:44] = 4
    score = np.where(classes == 4, 4.5, 1.5).astype("float32")
    found = extract(classes, score, grid, {"d": score}, min_area_ha=1)
    assert [round(f["area_ha"]) for f in found] == [25, 4]
    assert found[0]["geometry"].area == pytest.approx(250_000)
    assert found[0]["criterion_values"]["d"]["mean"] == 4.5


@pytest.fixture
def layers(tmp_path):
    road = gpd.GeoDataFrame(geometry=[LineString([(X - 500, Y + 1500), (X + 4500, Y + 1500)])], crs=UTM)
    road.to_file(tmp_path / "road.gpkg")
    park = gpd.GeoDataFrame(geometry=[box(X, Y, X + 1000, Y + 3000)], crs=UTM)
    park.to_crs(4326).to_file(tmp_path / "park.gpkg")
    _yy, xx = np.mgrid[0:100, 0:120]
    dem = write_raster(tmp_path / "dem.tif", xx * 2.0, Affine(50, 0, X - 1000, 0, -50, Y + 4000))
    return [
        Criterion("roads", "Roads", "distance", "cost", "lower_better", str(tmp_path / "road.gpkg"), "vector",
                  {"method": "linear", "min": 0, "max": 1500}, weight=0.6),
        Criterion("slope", "Slope", "slope", "cost", "lower_better", dem, "raster",
                  {"method": "linear", "min": 0, "max": 20}, weight=0.4),
        Criterion("park", "Park", "presence", "constraint", "custom", str(tmp_path / "park.gpkg"), "vector",
                  exclusion={"op": "inside"}),
    ]


def test_full_pipeline(layers):
    r = run(AREA, layers, 50, 500)
    by = {c["key"]: c for c in r.statistics["classes"]}
    assert by["excluded"]["km2"] == pytest.approx(3, rel=0.04)
    assert by["highly_suitable"]["km2"] > 0
    assert (r.classes[r.excluded] == 0).all()
    col, row = ~r.grid.transform * (X + 3000, Y + 1500)
    row, col = int(row), int(col)
    expected = 0.6 * r.scores["roads"][row, col] + 0.4 * r.scores["slope"][row, col]
    assert r.score[row, col] == pytest.approx(expected, abs=1e-5)
    # Slope is atan(2 m / 50 m); its score is 5 - 4 * slope / 20.
    assert r.scores["slope"][row, col] == pytest.approx(5 - 4 * np.degrees(np.arctan(0.04)) / 20, abs=0.01)


def test_pipeline_is_reproducible(layers):
    a, b = run(AREA, layers, 50, 500), run(AREA, layers, 50, 500)
    assert np.array_equal(a.score, b.score, equal_nan=True) and np.array_equal(a.classes, b.classes)


def test_pipeline_rejects_wrong_dataset_kind(layers):
    layers[1].kind = "vector"
    with pytest.raises(g.EngineError, match="Slope: .*needs a raster"):
        run(AREA, layers, 50, 500)


def test_sensitivity(layers):
    r = run(AREA, layers, 50, 500)
    stack = [r.scores["roads"], r.scores["slope"]]
    same = sensitivity.compare(stack, [0.6, 0.4], r.excluded, r.grid.mask, [2, 3, 4], r.score, r.classes)
    assert np.array_equal(same[1], r.classes)
    assert np.nanmax(np.abs(same[2])) < 1e-6
    runs, instability = sensitivity.one_at_a_time(stack, [0.6, 0.4], r.excluded, r.grid.mask, [2, 3, 4], r.classes)
    assert len(runs) == 4 and all(sum(x["weights"]) == pytest.approx(1) for x in runs)
    assert runs[0]["weights"] == pytest.approx([0.48, 0.52])
    assert 0 <= np.nanmin(instability) <= np.nanmax(instability) <= 1
