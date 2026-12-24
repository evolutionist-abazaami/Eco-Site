"""Inspection, validation and preparation of uploaded spatial files."""
from __future__ import annotations

import csv
import shutil
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import rasterio
from pyproj import CRS
from pyproj.exceptions import CRSError
from rasterio.warp import transform_bounds
from shapely import from_wkt, make_valid
from shapely.geometry import box, mapping
from shapely.geometry.base import BaseGeometry

FORMATS = {".geojson": "GeoJSON", ".json": "GeoJSON", ".zip": "Shapefile ZIP", ".gpkg": "GeoPackage",
           ".tif": "GeoTIFF", ".tiff": "GeoTIFF", ".csv": "CSV"}
MAX_UNZIPPED = 2 * 1024 ** 3
LON, LAT = ("longitude", "lon", "long", "lng"), ("latitude", "lat")
WKT = ("wkt", "geometry", "geom", "the_geom")
NEARBY_DEG = 0.6  # about 65 km: far enough for an airport that serves the district


class Invalid(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def issue(severity: str, code: str, message: str) -> dict:
    return {"severity": severity, "code": code, "message": message}


def read_shapefile_zip(path: Path) -> gpd.GeoDataFrame:
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise Invalid("bad_zip", "The ZIP file is damaged or is not a ZIP archive.") from exc
    with archive, tempfile.TemporaryDirectory() as tmp:
        files = [i for i in archive.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX")]
        if sum(i.file_size for i in files) > MAX_UNZIPPED:
            raise Invalid("zip_too_large", "The ZIP expands to more than 2 GB.")
        shps = [i for i in files if i.filename.lower().endswith(".shp")]
        if len(shps) != 1:
            raise Invalid("shapefile_count", f"The ZIP must contain exactly one .shp file; found {len(shps)}.")
        stem = shps[0].filename[:-4].lower()
        parts = {i.filename.lower()[len(stem):]: i for i in files if i.filename.lower().startswith(stem + ".")}
        missing = [e for e in (".shx", ".dbf") if e not in parts]
        if missing:
            raise Invalid("missing_components", f"The shapefile is missing {', '.join(missing)}.")
        # Fixed output names: nothing in the archive can choose where it is written.
        for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            if ext in parts:
                with archive.open(parts[ext]) as src, open(Path(tmp) / f"layer{ext}", "wb") as dst:
                    shutil.copyfileobj(src, dst)
        return gpd.read_file(Path(tmp) / "layer.shp")


def read_csv(path: Path) -> gpd.GeoDataFrame:
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            dialect = csv.Sniffer().sniff(f.read(8192), ",;\t|")
        table = pd.read_csv(path, encoding="utf-8-sig", sep=dialect.delimiter)
    except (UnicodeDecodeError, csv.Error, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise Invalid("bad_csv", "The CSV could not be read. Save it as UTF-8 with a header row.") from exc
    names = {str(c).strip().lower(): c for c in table.columns}
    lon, lat = next((names[n] for n in LON if n in names), None), next((names[n] for n in LAT if n in names), None)
    wkt = next((names[n] for n in WKT if n in names), None)
    if lon is not None and lat is not None:
        x, y = pd.to_numeric(table[lon], errors="coerce"), pd.to_numeric(table[lat], errors="coerce")
        bad = int((x.isna() | y.isna()).sum())
        if bad:
            raise Invalid("bad_coordinates", f"{bad} rows have missing or non-numeric coordinates.")
        return gpd.GeoDataFrame(table, geometry=gpd.points_from_xy(x, y), crs=4326)
    if wkt is not None:
        try:
            geometry = from_wkt(table[wkt].astype(str).to_numpy())
        except Exception as exc:
            raise Invalid("bad_wkt", f"Column '{wkt}' does not contain valid WKT geometry.") from exc
        return gpd.GeoDataFrame(table.drop(columns=wkt), geometry=geometry)
    if "x" in names and "y" in names:
        return gpd.GeoDataFrame(table, geometry=gpd.points_from_xy(table[names["x"]], table[names["y"]]))
    raise Invalid("no_geometry", "The CSV needs latitude and longitude columns, x and y columns, or a WKT column.")


def read_vector(path: Path, file_format: str, notes: list[dict]) -> gpd.GeoDataFrame:
    if file_format == "Shapefile ZIP":
        return read_shapefile_zip(path)
    if file_format == "CSV":
        return read_csv(path)
    try:
        layers = pyogrio.list_layers(path)
        layers = [row[0] for row in layers if row[1] is not None]
        if not layers:
            raise Invalid("no_geometry", "The file has no spatial layer.")
        if len(layers) > 1:
            notes.append(issue("warning", "multiple_layers", f"Only the first of {len(layers)} layers is used: {layers[0]}."))
        return gpd.read_file(path, layer=layers[0])
    except (pyogrio.errors.DataSourceError, pyogrio.errors.DataLayerError) as exc:
        raise Invalid("unreadable", f"The file could not be read as {file_format}.") from exc


def parse_crs(value: str) -> CRS:
    try:
        return CRS.from_user_input(int(value) if str(value).isdigit() else value)
    except CRSError as exc:
        raise Invalid("bad_crs", f"'{value}' is not a recognised coordinate reference system.") from exc


def crs_name(crs) -> str:
    c = CRS.from_user_input(crs)
    return f"EPSG:{c.to_epsg()}" if c.to_epsg() else c.name


def read_boundary(path: Path, file_format: str) -> BaseGeometry:
    """Read an uploaded study-area file as one valid EPSG:4326 geometry."""
    frame = read_vector(path, file_format, [])
    if frame.crs is None:
        raise Invalid("missing_crs", "The file has no coordinate reference system.")
    frame = frame[frame.geometry.notna()].to_crs(4326)
    frame = frame[frame.geom_type.isin(["Polygon", "MultiPolygon"])]
    if frame.empty:
        raise Invalid("not_polygon", "The study area must contain at least one polygon.")
    return frame.geometry.make_valid().union_all()


def inspect(path: Path, file_format: str, processed: Path, study_area: BaseGeometry | None = None,
            assigned_crs: str | None = None, attribute: str | None = None, repair: bool = False) -> dict:
    """Validate a file and write an analysis-ready copy to ``processed``.

    Returns dataset fields. An error-severity issue makes the dataset invalid.
    """
    issues: list[dict] = []
    out: dict = {"issues": issues, "status": "invalid", "meta": {}, "processed": None, "crs": None, "extent": None,
                 "geometry_type": None, "feature_count": None, "kind": None}
    try:
        if file_format == "GeoTIFF":
            out["kind"] = "raster"
            _raster(path, processed, assigned_crs, out, issues)
        else:
            out["kind"] = "vector"
            _vector(path, file_format, processed, assigned_crs, attribute, repair, out, issues)
    except Invalid as exc:
        issues.append(issue("error", exc.code, str(exc)))
    if out["extent"] is not None and study_area is not None:
        extent = out["extent"]
        if out["kind"] == "vector" and 0 < extent.distance(study_area) < NEARBY_DEG:
            issues.append(issue("warning", "only_nearby", "Every feature lies outside the study area. The dataset is only useful for distances."))
        elif not extent.intersects(study_area):
            issues.append(issue("error", "outside_study_area", "The dataset lies entirely outside the study area."))
        elif out["kind"] == "raster" and not extent.buffer(1e-6).covers(study_area):
            share = 100 * extent.intersection(study_area).area / study_area.area
            issues.append(issue("warning", "partial_coverage", f"The raster covers {share:.0f}% of the study area."))
    if out["extent"] is not None:
        out["extent"] = mapping(out["extent"])
    if not any(i["severity"] == "error" for i in issues):
        out["status"] = "ready"
    return out


def _vector(path, file_format, processed, assigned_crs, attribute, repair, out, issues) -> None:
    frame = read_vector(path, file_format, issues)
    if frame.empty:
        raise Invalid("empty", "The dataset contains no features.")
    if frame.crs is None:
        if not assigned_crs:
            raise Invalid("missing_crs", "The dataset has no coordinate reference system. Assign the correct one to continue.")
        frame = frame.set_crs(parse_crs(assigned_crs))
    out["crs"] = crs_name(frame.crs)
    out["feature_count"] = len(frame)
    columns = [c for c in frame.columns if c != frame.geometry.name]
    out["meta"]["attributes"] = [
        {"name": str(c), "type": str(frame[c].dtype),
         "values": sorted(map(str, frame[c].dropna().unique()))[:60] if frame[c].nunique() <= 60 else None}
        for c in columns]
    empty = int((frame.geometry.isna() | frame.geometry.is_empty).sum())
    if empty == len(frame):
        raise Invalid("no_geometry", "No feature has a geometry.")
    if empty:
        issues.append(issue("warning", "empty_geometry", f"{empty} features without geometry are ignored."))
        frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty]
    out["geometry_type"] = ", ".join(sorted(frame.geom_type.unique()))
    bounds = frame.to_crs(4326).total_bounds
    _check_bounds(bounds)
    out["extent"] = box(*bounds).buffer(1e-5).envelope
    bad = ~frame.geometry.is_valid
    if bad.any():
        if not repair:
            issues.append(issue("error", "invalid_geometry", f"{int(bad.sum())} features have invalid geometry. "
                                "Repair them here, or correct the source file."))
            return
        frame.loc[bad, frame.geometry.name] = frame.geometry[bad].map(make_valid)
        issues.append(issue("warning", "repaired_geometry", f"{int(bad.sum())} invalid geometries were repaired."))
    if attribute and attribute not in columns:
        issues.append(issue("error", "missing_attribute", f"Required attribute '{attribute}' is missing. "
                            f"Available: {', '.join(map(str, columns)) or 'none'}."))
        return
    processed = processed.with_suffix(".gpkg")
    processed.parent.mkdir(parents=True, exist_ok=True)
    processed.unlink(missing_ok=True)
    # "fid" is reserved by GeoPackage and fails when it is not a unique integer.
    frame.rename(columns={c: f"{c}_src" for c in columns if str(c).lower() == "fid"}).to_file(processed, driver="GPKG", layer="data")
    out["processed"] = processed


def _raster(path, processed, assigned_crs, out, issues) -> None:
    try:
        src = rasterio.open(path)
    except rasterio.errors.RasterioIOError as exc:
        raise Invalid("unreadable", "The file could not be read as a GeoTIFF.") from exc
    with src:
        crs = src.crs or (rasterio.CRS.from_wkt(parse_crs(assigned_crs).to_wkt()) if assigned_crs else None)
        if crs is None:
            raise Invalid("missing_crs", "The raster has no coordinate reference system. Assign the correct one to continue.")
        if src.transform.is_identity:
            raise Invalid("not_georeferenced", "The raster has no georeferencing.")
        if src.width * src.height > 200_000_000:
            raise Invalid("too_many_cells", "The raster exceeds 200 million cells. Clip it to the study region first.")
        out["crs"] = crs_name(crs.to_wkt())
        bounds = transform_bounds(crs, "EPSG:4326", *src.bounds)
        _check_bounds(bounds)
        out["extent"] = box(*bounds)
        out["geometry_type"] = "Raster"
        if src.count > 1:
            issues.append(issue("warning", "multiple_bands", f"Only band 1 of {src.count} is used."))
        if src.nodata is None and not src.dtypes[0].startswith("uint8"):
            issues.append(issue("warning", "no_nodata", "No NoData value is declared, so every cell is treated as valid."))
        factor = max(1, int(np.sqrt(src.width * src.height / 4e6)))
        sample = src.read(1, masked=True, out_shape=(max(1, src.height // factor), max(1, src.width // factor)))
        values = np.ma.masked_invalid(sample).compressed()
        if not values.size:
            raise Invalid("all_nodata", "The raster has no valid cells.")
        unique = np.unique(values)
        out["meta"].update(
            width=src.width, height=src.height, dtype=src.dtypes[0], nodata=None if src.nodata is None else str(src.nodata),
            resolution=[abs(src.transform.a), abs(src.transform.e)], unit="degrees" if crs.is_geographic else "metres",
            approx_resolution_m=abs(src.transform.a) * (111_320 if crs.is_geographic else crs.linear_units_factor[1]),
            stats={"min": float(values.min()), "max": float(values.max()), "mean": float(values.mean()),
                   "std": float(values.std())},
            classes=[f"{v:g}" for v in unique] if unique.size <= 40 else None)
        processed = processed.with_suffix(".tif")
        processed.parent.mkdir(parents=True, exist_ok=True)
        profile = {"driver": "GTiff", "width": src.width, "height": src.height, "count": 1, "dtype": src.dtypes[0],
                   "crs": crs, "transform": src.transform, "nodata": src.nodata, "compress": "deflate", "tiled": True}
        with rasterio.open(processed, "w", **profile) as dst:
            for _, window in dst.block_windows(1):
                dst.write(src.read(1, window=window), 1, window=window)
        out["processed"] = processed


def _check_bounds(b) -> None:
    if not np.isfinite(b).all() or b[0] < -180.01 or b[2] > 180.01 or b[1] < -90.01 or b[3] > 90.01:
        raise Invalid("bad_coordinates", "Coordinates fall outside the valid range, so the coordinate reference system is probably wrong.")
