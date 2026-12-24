"""The complete workflow on the synthetic demonstration workspace."""
import csv
import io

import numpy as np
import pytest
import rasterio

RES = {"resolution_m": 100}


@pytest.fixture(scope="module")
def user(account):
    return account()


@pytest.fixture(scope="module")
def ws(user):
    return user.post("/workspaces/demo", 201)


@pytest.fixture(scope="module")
def body(user, ws):
    config = user.get(f"/ahp/configurations?workspace_id={ws['id']}", 200)[0]
    return {"workspace_id": ws["id"], "name": "Run", "ahp_configuration_id": config["id"], "constraint_codes": ["protected", "flood"], "processing": RES}


def execute(user, body):
    from app.services.runner import work_once
    a = user.post("/analysis", 201, json=body)
    user.post(f"/analysis/{a['id']}/run", 202)
    assert user.get(f"/analysis/{a['id']}/status", 200)["status"] == "pending"
    assert work_once()
    return user.get(f"/analysis/{a['id']}/status", 200)


@pytest.fixture(scope="module")
def done(user, body):
    s = execute(user, body)
    assert s["status"] == "completed", s
    return user.get(f"/analysis/{s['id']}/results", 200)


def test_demo_is_labelled_synthetic(user, ws, done):
    data = user.get(f"/datasets?workspace_id={ws['id']}", 200)
    assert len(data) == 12 and all(d["is_synthetic"] and d["status"] == "ready" and "[SYNTHETIC]" in d["name"] for d in data)
    assert ws["is_demo"] and done["uses_synthetic"]


def test_statistics_are_consistent(done):
    s = done["statistics"]
    assert sum(c["cells"] for c in s["classes"]) + s["nodata"]["cells"] == s["total"]["cells"]
    assert s["total"]["km2"] == pytest.approx(s["study_area_polygon_km2"], rel=0.01)
    assert s["total"]["hectares"] == pytest.approx(100 * s["total"]["km2"])
    assert sum(done["weights"].values()) == pytest.approx(1)


def test_stored_raster_matches_weighted_sum(done, client):
    from app.services import runner
    out = runner.folder(done["id"])
    scores, _, crs = runner.read_bands(out / "scores.tif")
    final = runner.read_bands(out / "suitability.tif")[0]["suitability"]
    expected = sum(done["weights"][k] * v for k, v in scores.items())
    ok = np.isfinite(final)
    assert ok.any() and np.allclose(final[ok], expected[ok], atol=1e-4)
    classes = runner.read_bands(out / "classes.tif")[0]["classes"]
    masks = runner.read_bands(out / "masks.tif")[0]
    assert (classes[masks["excluded"] == 1] == 0).all()
    assert crs.to_epsg() == 32630


def test_analysis_is_reproducible(user, body, done):
    again = execute(user, body)
    assert user.get(f"/analysis/{again['id']}/results", 200)["checksums"] == done["checksums"]


def test_point_explanation_adds_up(user, done):
    found = done["candidates"]["features"]
    assert found and all(f["properties"]["area_ha"] >= 10 for f in found)
    lon, lat = found[0]["properties"]["location"]
    r = user.get(f"/analysis/{done['id']}/inspect?lon={lon}&lat={lat}", 200)
    assert r["inside"] and r["class_label"] == "Highly suitable"
    assert sum(c["contribution"] for c in r["criteria"] if c["contribution"] is not None) == pytest.approx(r["score"], abs=1e-4)
    assert not any(c["excludes"] for c in r["criteria"])
    assert user.get(f"/analysis/{done['id']}/inspect?lon=0&lat=0", 200) == {"inside": False}


def test_layers_and_exports(user, done):
    base = f"/analysis/{done['id']}"
    for layer in ("classes", "suitability", "slope"):
        assert user.get(f"{base}/layers/{layer}", 200)["image"].startswith("data:image/png")
    assert user.get(f"{base}/layers/nope").status_code == 404
    with rasterio.open(io.BytesIO(user.get(f"{base}/export/classes.tif", 200).content)) as src:
        assert src.nodata == 255 and "DEMONSTRATION" in src.tags()["WARNING"]
    assert len(user.get(f"{base}/export/candidates.geojson", 200)["features"]) == len(done["candidates"]["features"])
    rows = list(csv.DictReader(io.StringIO(user.get(f"{base}/export/statistics.csv", 200).text)))
    assert rows[-1]["class"] == "Total" and "Synthetic" in rows[0]["note"]
    assert user.get(f"{base}/export/..%2F..%2Fsecret").status_code == 404
    assert user.get(f"{base}/export/raw.tif").status_code == 404


def test_sensitivity_preserves_baseline(user, done):
    base = f"/analysis/{done['id']}/sensitivity"
    same = user.post(f"{base}/scenario", 201, json={"name": "Same", "weights": done["weights"]})["results"]
    assert same["changed_percent"] == 0 and same["statistics"]["classes"] == done["statistics"]["classes"]
    equal = user.post(f"{base}/scenario", 201, json={"name": "Equal", "weights": dict.fromkeys(done["weights"], 1)})
    assert equal["results"]["weights"]["slope"] == pytest.approx(1 / len(done["weights"])) and equal["results"]["changed_percent"] > 0
    oat = user.post(f"{base}/one-at-a-time", 201, json={"change": 0.25})
    assert len(oat["results"]["runs"]) == 2 * len(done["weights"])
    assert oat["results"]["stable_percent"] + oat["results"]["unstable_percent"] == pytest.approx(100)
    for run, layer in ((equal, "difference"), (equal, "classes"), (oat, "instability")):
        user.get(f"{base}/{run['id']}/layers/{layer}", 200)
    assert user.post(f"{base}/scenario", json={"name": "x", "weights": {"slope": 1}}).status_code == 422
    assert user.get(f"/analysis/{done['id']}/results", 200)["checksums"] == done["checksums"]


def test_report(user, done, account):
    r = user.post("/reports/generate", 201, json={"analysis_id": done["id"], "title": "Demo report"})
    pdf = user.get(f"/reports/{r['id']}", 200)
    assert pdf.content.startswith(b"%PDF") and len(pdf.content) > 50_000
    other = account()
    assert other.get(f"/reports/{r['id']}").status_code == 404
    assert other.get(f"/analysis/{done['id']}/results").status_code == 404
    assert done["id"] not in [a["id"] for a in other.get("/analysis", 200)]


def test_configuration_problems_are_refused(user, ws, body):
    rows = {c["code"]: c for c in user.get(f"/workspaces/{ws['id']}/criteria", 200)}
    assert "not a constraint" in user.post("/analysis", json={**body, "constraint_codes": ["slope"]}).json()["detail"]
    m = [[1, 9, 1 / 9], [1 / 9, 1, 9], [9, 1 / 9, 1]]
    bad = user.post("/ahp/configurations", 201, json={"workspace_id": ws["id"], "name": "Bad", "matrix": m, "expert_source": "Test",
                                                      "criteria_codes": ["slope", "soil", "groundwater"]})
    off = user.post("/ahp/configurations", 201, json={"workspace_id": ws["id"], "name": "Off", "matrix": [[1] * 3] * 3, "expert_source": "Test",
                                                 "criteria_codes": ["slope", "soil", "elevation"]})
    assert "inactive" in user.post("/analysis", json={**body, "ahp_configuration_id": off["id"]}).json()["detail"]
    assert "consistency ratio" in user.post("/analysis", json={**body, "ahp_configuration_id": bad["id"]}).json()["detail"]
    user.post("/analysis", 201, json={**body, "ahp_configuration_id": bad["id"], "accept_inconsistent": True})
    c = rows["soil"]
    edit = {k: v for k, v in c.items() if k not in ("id", "code", "workspace_id", "weight", "sort_order")}
    user.put(f"/workspaces/{ws['id']}/criteria/{c['id']}", 200, json={**edit, "dataset_id": None})
    assert "no dataset" in user.post("/analysis", json=body).json()["detail"]
    user.put(f"/workspaces/{ws['id']}/criteria/{c['id']}", 200, json=edit)


def test_failure_is_reported(user, body):
    s = execute(user, {**body, "processing": {"resolution_m": 5, "buffer_m": 50000}})
    assert s["status"] == "failed" and "coarser" in s["error"]


def test_changed_dataset_is_detected(user, ws, body):
    from app.services import storage
    a = user.post("/analysis", 201, json=body)
    d = next(c for c in a["configuration"]["criteria"] if c["code"] == "flood")["dataset"]
    path = storage.path(d["processed_key"])
    original = path.read_bytes()
    path.write_bytes(original + b"x")
    try:
        s = execute(user, body)
        assert s["status"] == "failed" and "changed after" in s["error"]
    finally:
        path.write_bytes(original)
