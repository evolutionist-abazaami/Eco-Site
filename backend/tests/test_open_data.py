"""The open-data workspace builder, without using the network."""
import numpy as np
import pytest
from shapely.geometry import box, shape

from app import open_data as o
from app.engine import ahp


def test_published_judgments_are_consistent():
    r = ahp.calculate(ahp.build_matrix(len(o.CODES), o.JUDGMENTS).tolist())
    assert r.is_consistent and r.weights[0] == max(r.weights)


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


def test_osm_relation_with_a_hole():
    def way(b, role):
        return {"type": "way", "role": role, "geometry": [{"lon": x, "lat": y} for x, y in box(*b).exterior.coords]}
    lake = o.osm_geometry({"type": "relation", "id": 1, "members": [way((0, 0, 4, 4), "outer"), way((1, 1, 2, 2), "inner")]}, True)
    assert lake.area == pytest.approx(15)
    assert o.osm_geometry({"type": "relation", "id": 2, "members": []}, True) is None


def test_workspace_from_layers_runs(client, account, monkeypatch):
    """Everything after the downloads, using the synthetic layers as stand-ins."""
    from app.services import demo, runner
    uses = {"water": "water_distance", "settlements": "settlement_distance", "elevation": "slope", "landcover": "landcover",
            "protected": "protected", "soil": "soil", "population": "population"}

    def fake(area, folder, say):
        layers = demo.build(area, folder)
        out = [{**x, "use": uses[x["category"]], "data_source": "test", "licence": "test"} for x in layers if x["category"] in uses]
        road = next(x for x in layers if x["category"] == "roads")
        return out + [{**road, "use": u, "data_source": "test", "licence": "test"} for u in ("highway_distance", "road_distance")]
    monkeypatch.setattr(o, "build", fake)
    user = account()
    ws = o.create_workspace(user.email, "Ejisu Municipal", say=lambda _: None)
    rows = {c["code"]: c for c in user.get(f"/workspaces/{ws}/criteria", 200)}
    assert all(rows[c]["dataset_id"] and rows[c]["justification_status"] == "literature" and "PMC6812205" in rows[c]["justification"] for c in o.CODES)
    assert not any(rows[c]["is_active"] for c in o.OFF)
    # Every stored rule must also pass the checks applied when a person edits it.
    for c in rows.values():
        body = {k: v for k, v in c.items() if k not in ("id", "workspace_id", "code", "sort_order", "weight")}
        user.put(f"/workspaces/{ws}/criteria/{c['id']}", 200, json=body)
    config = user.get(f"/ahp/configurations?workspace_id={ws}", 200)[0]
    a = user.post("/analysis", 201, json={"workspace_id": str(ws), "name": "Open", "ahp_configuration_id": config["id"],
                                         "constraint_codes": ["landcover", "protected"], "processing": {"resolution_m": 120}})
    user.post(f"/analysis/{a['id']}/run", 202)
    assert runner.work_once()
    result = user.get(f"/analysis/{a['id']}/results", 200)
    assert set(result["weights"]) == set(o.CODES)
    assert shape(result["configuration"]["study_area"]).area > 0


def test_unknown_district_or_account(client, account):
    with pytest.raises(SystemExit, match="Name one district"):
        o.create_workspace("nobody@example.com", "Atlantis")
    with pytest.raises(SystemExit, match="No active analyst"):
        o.create_workspace("nobody@example.com", "Ejisu Municipal")
