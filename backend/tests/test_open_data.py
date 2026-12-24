"""The open-data workspace builder, without using the network."""
import numpy as np
import pytest
from affine import Affine
from shapely.geometry import shape

from app import open_data as o
from app.engine import ahp


def test_published_judgments_are_consistent():
    for codes in (o.CODES, o.CODES[:-1]):  # with and without a railway
        r = ahp.calculate(o.judgments(codes))
        assert len(r.weights) == len(codes) and r.is_consistent and r.weights[0] == max(r.weights)
    m = o.judgments(["settlement_distance", "highway_distance"])
    assert m == [[1, 4], [0.25, 1]]


def test_urban_blocks_need_enough_people():
    labels = np.zeros((40, 40), dtype="int32")
    labels[2:18, 2:18], labels[30:36, 30:36] = 1, 2
    people = np.full((4, 4), np.nan)
    people[0, 0], people[1, 1], people[3, 3] = 3000, 2500, 900
    fine, coarse = Affine(1, 0, 0, 0, -1, 40), Affine(10, 0, 0, 0, -10, 40)
    assert o.urban_labels(labels, fine, people, coarse) == {1}
    assert o.urban_labels(labels, fine, people, coarse, least=500) == {1, 2}


def test_tiles():
    assert o.tiles((-1.6, 6.4, -1.2, 6.8), 3) == [("N06", "W003")]
    assert o.tiles((-1.6, 6.4, -0.5, 7.2), 1) == [("N06", "W002"), ("N06", "W001"), ("N07", "W002"), ("N07", "W001")]
    assert o.tiles((0.2, 5.8, 0.4, 5.9), 3) == [("N03", "E000")]


def test_settlements_keep_blocks_and_drop_roads():
    cover = np.full((60, 60), 40, dtype="uint8")
    cover[5:20, 5:20] = 50    # 2.25 ha block
    cover[40, :] = 50         # a road, one cell wide
    cover[50:54, 50:54] = 50  # 0.16 ha
    found = o.settlements(cover, 0.01)
    assert found[10, 10] and not found[40].any() and not found[50:54, 50:54].any()
    assert not o.settlements(np.full((9, 9), 10), 0.01).any()


@pytest.mark.parametrize(("sand", "silt", "clay", "name"), [
    (92, 5, 3, "Sand"), (82, 12, 6, "Loamy sand"), (65, 25, 10, "Sandy loam"), (40, 40, 20, "Loam"), (20, 65, 15, "Silt loam"),
    (6, 88, 6, "Silt"), (60, 13, 27, "Sandy clay loam"), (32, 34, 34, "Clay loam"), (10, 56, 34, "Silty clay loam"),
    (52, 6, 42, "Sandy clay"), (6, 47, 47, "Silty clay"), (20, 20, 60, "Clay")])
def test_usda_texture(sand, silt, clay, name):
    assert o.usda_texture(sand, silt, clay) == name


def test_density_counts_empty_cells_as_zero():
    people = np.full((41, 41), np.nan)
    people[20, 20] = 121
    d = o.density(people, 0.01)
    assert d[20, 20] == pytest.approx(100) and d[0, 0] == 0 and (d >= 0).all()


def test_drainage_follows_the_valley_and_crosses_a_hollow():
    y, x = np.mgrid[0:90, 0:90].astype("float64")
    dem = np.abs(x - 46) * 2 + (90 - y)  # a valley along column 46 that falls towards the last row
    dem[40:46, 43:49] -= 30              # a hollow in its floor must not stop the flow
    lines = o.drainage(dem, Affine(1, 0, 0, 0, -1, 90), 0.01, least_km2=20)
    assert len(lines) == 1
    x0, y0, x1, y1 = lines[0].bounds
    assert 43 <= x0 and x1 <= 50 and y0 < 3 and y1 > 40
    assert o.drainage(dem, Affine(1, 0, 0, 0, -1, 90), 0.01, least_km2=500) == []


def test_osm_extract_with_a_lake_that_has_an_island(tmp_path):
    corners = [(x, y) for a, b in ((1, 5), (2, 3)) for x, y in ((a, a), (b, a), (b, b), (a, b))]
    nodes = "".join(f'<node id="{i + 1}" version="1" lon="{x}" lat="{y}"/>' for i, (x, y) in enumerate(corners))
    ways = "".join(f'<way id="{w}" version="1">' + "".join(f'<nd ref="{n}"/>' for n in ns) + f"{tag}</way>" for w, ns, tag in (
        (11, (1, 2, 3, 4, 1), ""), (12, (5, 6, 7, 8, 5), ""), (13, (1, 3), '<tag k="highway" v="trunk"/>'), (14, (2, 3), '<tag k="highway" v="footway"/>')))
    lake = ('<relation id="21" version="1"><member type="way" ref="11" role="outer"/><member type="way" ref="12" role="inner"/>'
            '<tag k="type" v="multipolygon"/><tag k="natural" v="water"/><tag k="name" v="Lake"/></relation>')
    path = tmp_path / "small.osm"
    path.write_text(f'<osm version="0.6">{nodes}<node id="99" version="1" lon="3" lat="3"><tag k="place" v="village"/></node>{ways}{lake}</osm>')
    found = o.read_osm(path, (1, 1, 5, 5))
    assert {k: len(v) for k, v in found.items()} == {"points": 1, "lines": 1, "multipolygons": 1}
    lake = o.features(found["multipolygons"], found["multipolygons"]["natural"] == "water")
    assert lake.geometry[0].area == pytest.approx(15) and lake.name[0] == "Lake" and lake.osm_id[0] == "21"


def test_workspace_from_layers_runs(client, account, monkeypatch):
    """Everything after the downloads, using the synthetic layers as stand-ins."""
    from app.services import demo, runner
    uses = {"water": "water_distance", "settlements": "settlement_distance", "elevation": "slope", "landcover": "landcover",
            "protected": "protected", "soil": "soil", "population": "population", "flood": "flood", "airport": "airport_distance"}

    def fake(area, folder, say):
        layers = demo.build(area, folder)
        out = [{**x, "use": uses[x["category"]], "data_source": "test", "licence": "test"} for x in layers if x["category"] in uses]
        road = next(x for x in layers if x["category"] == "roads")
        return out + [{**road, "use": u, "data_source": "test", "licence": "test"} for u in ("highway_distance", "road_distance", "urban_distance")]
    monkeypatch.setattr(o, "build", fake)
    user = account()
    ws = o.create_workspace(user.email, "Ejisu Municipal", say=lambda _: None)
    rows = {c["code"]: c for c in user.get(f"/workspaces/{ws}/criteria", 200)}
    used = [c for c in o.CODES if c != "railway_distance"]  # the stand-in layers have no railway
    assert all(rows[c]["dataset_id"] and rows[c]["justification_status"] == "literature" and "PMC6812205" in rows[c]["justification"] for c in used)
    assert all(rows[c]["dataset_id"] and "World Bank" in rows[c]["justification"] for c in o.CONSTRAINTS)
    assert not rows["railway_distance"]["is_active"] and rows["railway_distance"]["weight"] is None
    assert not any(rows[c]["is_active"] for c in o.OFF)
    # Every stored rule must also pass the checks applied when a person edits it.
    for c in rows.values():
        body = {k: v for k, v in c.items() if k not in ("id", "workspace_id", "code", "sort_order", "weight")}
        user.put(f"/workspaces/{ws}/criteria/{c['id']}", 200, json=body)
    config = user.get(f"/ahp/configurations?workspace_id={ws}", 200)[0]
    a = user.post("/analysis", 201, json={"workspace_id": str(ws), "name": "Open", "ahp_configuration_id": config["id"],
                                         "constraint_codes": o.CONSTRAINTS, "processing": {"resolution_m": 120}})
    user.post(f"/analysis/{a['id']}/run", 202)
    assert runner.work_once()
    result = user.get(f"/analysis/{a['id']}/results", 200)
    assert set(result["weights"]) == set(used)
    assert shape(result["configuration"]["study_area"]).area > 0


def test_unknown_district_or_account(client, account):
    with pytest.raises(SystemExit, match="Name one district"):
        o.create_workspace("nobody@example.com", "Atlantis")
    with pytest.raises(SystemExit, match="No active analyst"):
        o.create_workspace("nobody@example.com", "Ejisu Municipal")
