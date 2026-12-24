"""Authentication, authorisation, row-level security, workspaces, datasets, criteria."""
import io
import json
import logging
import re
import zipfile

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from affine import Affine
from shapely.geometry import Point, Polygon, box, mapping
from sqlalchemy import text

AREA = box(-1.6, 6.6, -1.5, 6.7)


@pytest.fixture(scope="module")
def ana(account):
    return account()


@pytest.fixture(scope="module")
def ws(ana):
    w = ana.post("/workspaces", 201, json={"name": "Study"})
    return ana.put(f"/workspaces/{w['id']}/study-area", 200, json={"geometry": mapping(AREA)})


def upload(user, ws, name, content, category="roads", **data):
    return user.post("/datasets/upload", files={"file": (name, content)}, data={"workspace_id": ws["id"], "category": category, **data})


def inspect(user, ws, name, content, category="roads", **data):
    r = upload(user, ws, name, content, category, **data)
    assert r.status_code == 201, r.text
    return user.get(f"/datasets/{r.json()['id']}", 200)


def codes(d):
    return {i["code"] for i in d["issues"]}


# Authentication ------------------------------------------------------------
def test_login_and_me(client, account):
    a = account("Login@Example.com")
    assert a.get("/auth/me", 200)["email"] == "login@example.com"
    ok = client.post("/auth/login", json={"email": "login@example.com", "password": "correct horse battery"})
    assert ok.status_code == 200
    for email, pw in (("login@example.com", "wrong"), ("nobody@example.com", "wrong")):
        r = client.post("/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 401 and r.json()["detail"] == "The email or password is incorrect."
    assert client.post("/auth/register", json={"email": "LOGIN@example.com", "password": "x" * 12, "full_name": "x"}).status_code == 409


@pytest.mark.parametrize("url", ["/auth/me", "/workspaces", "/datasets", "/criteria", "/analysis", "/reports", "/admin/users"])
def test_endpoints_need_sign_in(client, url):
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_password_reset(client, account, caplog):
    a = account("reset@example.com")
    with caplog.at_level(logging.WARNING):
        known = client.post("/auth/forgot-password", json={"email": a.email}).json()
        assert client.post("/auth/forgot-password", json={"email": "ghost@example.com"}).json() == known
    token = re.search(r"token=([\w-]+)", caplog.text)[1]
    body = {"token": token, "password": "a brand new password"}
    assert client.post("/auth/reset-password", json=body).status_code == 200
    assert client.post("/auth/reset-password", json=body).status_code == 400  # single use
    assert a.get("/auth/me").status_code == 401  # earlier sessions end
    assert client.post("/auth/login", json={"email": a.email, "password": "a brand new password"}).status_code == 200


# Authorisation -------------------------------------------------------------
def test_private_workspace_is_hidden(ana, ws, account):
    other = account()
    assert other.get(f"/workspaces/{ws['id']}").status_code == 404
    assert other.patch(f"/workspaces/{ws['id']}", json={"name": "x"}).status_code == 404
    assert other.get(f"/datasets?workspace_id={ws['id']}").status_code == 404
    assert upload(other, ws, "a.csv", b"lat,lon\n1,1").status_code == 404
    assert ws["id"] not in [w["id"] for w in other.get("/workspaces", 200)]


def test_sharing_and_publishing(ana, account):
    w = ana.post("/workspaces", 201, json={"name": "Shared"})
    url, other = f"/workspaces/{w['id']}", account()
    ana.post(f"{url}/members", 201, json={"email": other.email})
    assert other.get(url, 200)["can_edit"] is False
    assert other.patch(url, json={"name": "x"}).status_code == 403
    ana.post(f"{url}/members", 201, json={"email": other.email, "can_edit": True})
    other.patch(url, 200, json={"name": "Renamed"})
    assert other.delete(url).status_code == 403
    ana.delete(f"{url}/members/{other.id}", 204)
    assert other.get(url).status_code == 404
    ana.patch(url, 200, json={"is_published": True})
    assert other.get(url, 200)["can_edit"] is False
    ana.delete(url, 204)


def test_roles(account):
    from app.make_admin import make_admin
    admin, user = account(), account()
    assert (admin.role, user.role) == ("analyst", "analyst")
    assert make_admin(admin.email.upper()) and not make_admin("nobody@example.com")
    assert user.get("/admin/users").status_code == 403
    admin.patch(f"/admin/users/{user.id}", 200, json={"role": "viewer"})
    assert user.post("/workspaces", json={"name": "x"}).status_code == 403
    assert admin.patch(f"/admin/users/{admin.id}", json={"role": "viewer"}).status_code == 422
    admin.patch(f"/admin/users/{user.id}", 200, json={"is_active": False})
    assert user.get("/auth/me").status_code == 401
    assert any(r["action"] == "user.updated" for r in admin.get("/admin/audit", 200))


def test_row_level_security_without_api_checks(client, ana, ws, account):
    """Raw SQL as the API's database role sees nothing without the right user."""
    from app.db import session_for
    with session_for(account().id) as db:
        assert db.scalar(text("SELECT count(*) FROM workspaces WHERE id = :i"), {"i": ws["id"]}) == 0
        assert db.scalar(text("SELECT count(*) FROM workspace_criteria WHERE workspace_id = :i"), {"i": ws["id"]}) == 0
        assert db.execute(text("UPDATE workspaces SET name = 'stolen' WHERE id = :i"), {"i": ws["id"]}).rowcount == 0
    with session_for(None) as db:
        assert db.scalar(text("SELECT count(*) FROM workspaces")) == 0
    with session_for(ana.id) as db:
        assert db.scalar(text("SELECT count(*) FROM workspaces WHERE id = :i"), {"i": ws["id"]}) == 1


# Study areas ---------------------------------------------------------------
def test_study_area_sources(ana, ws):
    assert ws["area_km2"] == pytest.approx(122.3, rel=0.01)
    w = ana.post("/workspaces", 201, json={"name": "Areas"})
    url = f"/workspaces/{w['id']}/study-area"
    ejisu = next(b for b in ana.get("/boundaries", 200) if b["name"] == "Ejisu Municipal")
    r = ana.put(url, 200, json={"admin_area_id": ejisu["id"]})
    assert r["region"] == "Ashanti Region" and r["area_km2"] == pytest.approx(411, abs=1)
    r = ana.post(f"{url}/upload", 200, files={"file": ("a.geojson", gpd.GeoSeries([AREA], crs=4326).to_json().encode())})
    assert r["study_area_source"] == "Uploaded file: a.geojson"
    for bad in ({"type": "Point", "coordinates": [0, 0]}, {"type": "Polygon"}, mapping(box(500, 1, 501, 2))):
        assert ana.put(url, json={"geometry": bad}).status_code == 422


# Datasets ------------------------------------------------------------------
def shapefile(tmp_path, drop=(), crs=4326):
    gpd.GeoDataFrame({"kind": ["a"]}, geometry=[Point(-1.55, 6.65)], crs=crs).to_file(tmp_path / "x.shp")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in tmp_path.glob("x.*"):
            if f.suffix not in drop:
                z.write(f, f"folder/{f.name}")
    return buf.getvalue()


def test_vector_formats(ana, ws, tmp_path):
    frame = gpd.GeoDataFrame({"fid": ["a", "b"], "v": [1, 2]}, geometry=[Point(-1.55, 6.65), Point(-1.52, 6.62)], crs=4326)
    frame[["v", "geometry"]].to_crs(32630).to_file(tmp_path / "p.gpkg")
    for name, content in {"p.geojson": frame.to_json().encode(), "p.gpkg": (tmp_path / "p.gpkg").read_bytes(),
                          "p.csv": b"name,Latitude,Longitude\nx,6.65,-1.55\ny,6.62,-1.52\n"}.items():
        d = inspect(ana, ws, name, content)
        assert d["status"] == "ready" and d["feature_count"] == 2, d["issues"]
        assert d["geometry_type"] == "Point" and len(d["sha256"]) == 64
        assert len(ana.get(f"/datasets/{d['id']}/preview", 200)["geojson"]["features"]) == 2
    d = inspect(ana, ws, "s.zip", shapefile(tmp_path))
    assert d["status"] == "ready" and d["crs"] == "EPSG:4326"


def test_missing_crs_can_be_assigned(ana, ws, tmp_path):
    d = inspect(ana, ws, "s.zip", shapefile(tmp_path, drop=(".prj",)))
    assert d["status"] == "invalid" and codes(d) == {"missing_crs"}
    assert ana.post(f"/datasets/{d['id']}/validate", json={"assigned_crs": "nonsense"}).status_code == 422
    assert ana.post(f"/datasets/{d['id']}/validate", 200, json={"assigned_crs": "4326"})["status"] == "ready"


def test_bad_files_are_reported(ana, ws, tmp_path):
    assert upload(ana, ws, "x.exe", b"MZ").status_code == 415
    assert "missing_components" in codes(inspect(ana, ws, "s.zip", shapefile(tmp_path, drop=(".dbf",))))
    assert "bad_zip" in codes(inspect(ana, ws, "s.zip", b"not a zip"))
    assert "unreadable" in codes(inspect(ana, ws, "r.tif", b"not a tiff"))
    assert "unreadable" in codes(inspect(ana, ws, "r.geojson", b"{"))
    assert "no_geometry" in codes(inspect(ana, ws, "r.csv", b"a,b\n1,2\n"))
    assert "outside_study_area" in codes(inspect(ana, ws, "far.csv", b"lat,lon\n50,10\n"))
    near = inspect(ana, ws, "near.csv", b"lat,lon\n6.715,-1.75\n")  # an airport beside the district still matters
    assert near["status"] == "ready" and "only_nearby" in codes(near)
    assert "bad_coordinates" in codes(inspect(ana, ws, "far.csv", b"lat,lon\n6.6,\n"))
    d = inspect(ana, ws, "a.csv", b"lat,lon\n6.65,-1.55\n", required_attribute="texture")
    assert d["status"] == "invalid" and "missing_attribute" in codes(d)


def test_invalid_geometry_needs_explicit_repair(ana, ws):
    bowtie = Polygon([(-1.56, 6.64), (-1.54, 6.66), (-1.54, 6.64), (-1.56, 6.66)])
    d = inspect(ana, ws, "b.geojson", gpd.GeoSeries([bowtie], crs=4326).to_json().encode())
    assert d["status"] == "invalid" and "invalid_geometry" in codes(d)
    d = ana.post(f"/datasets/{d['id']}/validate", 200, json={"repair": True})
    assert d["status"] == "ready" and "repaired_geometry" in codes(d)


def raster_bytes(tmp_path, **kw):
    options = {"crs": "EPSG:4326", "nodata": -9999, **kw}
    with rasterio.open(tmp_path / "r.tif", "w", driver="GTiff", width=50, height=60, count=1, dtype="float32",
                       transform=Affine(0.002, 0, -1.58, 0, -0.002, 6.7), **options) as dst:
        dst.write(np.arange(3000, dtype="float32").reshape(60, 50), 1)
    return (tmp_path / "r.tif").read_bytes()


def test_raster(ana, ws, tmp_path):
    d = inspect(ana, ws, "r.tif", raster_bytes(tmp_path), "elevation")
    assert d["status"] == "ready" and d["meta"]["stats"]["max"] == 2999
    assert codes(d) == {"partial_coverage"}
    p = ana.get(f"/datasets/{d['id']}/preview", 200)
    assert p["image"].startswith("data:image/png") and p["coordinates"][0] == pytest.approx([-1.58, 6.7], abs=1e-3)
    assert "missing_crs" in codes(inspect(ana, ws, "r.tif", raster_bytes(tmp_path, crs=None), "elevation"))
    ana.delete(f"/datasets/{d['id']}", 204)
    assert ana.get(f"/datasets/{d['id']}").status_code == 404


# Criteria and AHP ----------------------------------------------------------
def test_criteria(ana, ws, account):
    rows = ana.get(f"/workspaces/{ws['id']}/criteria", 200)
    assert len(rows) == 13 and {r["justification_status"] for r in rows} == {"illustrative", "literature"}
    c = next(r for r in rows if r["code"] == "road_distance")
    url = f"/workspaces/{ws['id']}/criteria/{c['id']}"
    body = {k: v for k, v in c.items() if k not in ("id", "code", "workspace_id", "weight", "sort_order")}
    assert ana.put(url, 200, json={**body, "name": "Roads"})["name"] == "Roads"
    for change in ({"direction": "higher_better"}, {"standardisation": None}, {"justification_status": "literature", "justification": ""},
                   {"standardisation": {"method": "classes", "classes": [{"min": None, "max": 5, "score": 9}]}},
                   {"standardisation": {"method": "linear", "min": 5}}, {"exclusion": {"op": "boom", "value": 1}}):
        assert ana.put(url, json={**body, **change}).status_code == 422, change
    assert ana.post("/criteria", json={**body, "code": "new_one"}).status_code == 403


def test_ahp_api(ana, ws):
    m = [[1, 3, 5], [0.333, 1, 3], [0.2, 0.333, 1]]
    assert ana.post("/ahp/calculate", 200, json={"matrix": m})["weights"][0] == pytest.approx(0.637, abs=1e-3)
    assert ana.post("/ahp/consistency", 200, json={"matrix": m})["is_consistent"]
    assert ana.post("/ahp/calculate", json={"matrix": [[1, 3], [3, 1]]}).status_code == 422
    body = {"workspace_id": ws["id"], "name": "W", "criteria_codes": ["slope", "soil", "water_distance"], "matrix": m, "expert_source": "Test panel"}
    saved = ana.post("/ahp/configurations", 201, json=body)
    assert saved["results"]["consistency_ratio"] < 0.1
    weights = {c["code"]: c["weight"] for c in ana.get(f"/workspaces/{ws['id']}/criteria", 200)}
    assert weights["slope"] == pytest.approx(0.637, abs=1e-3) and weights["elevation"] is None
    assert ana.post("/ahp/configurations", json={**body, "criteria_codes": ["slope", "soil", "protected"]}).status_code == 422
    assert ana.post("/ahp/configurations", json={**body, "criteria_codes": ["slope", "slope", "soil"]}).status_code == 422
    assert json.dumps(ana.get(f"/ahp/configurations?workspace_id={ws['id']}", 200)).count(saved["id"]) == 1
