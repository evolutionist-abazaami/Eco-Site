"""Analysis grid, and loading of vector and raster sources onto it.

Every layer is brought to one projected, metre-based grid. Continuous layers
are float32 with NaN as NoData.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import shapely
from affine import Affine
from pyproj import CRS
from rasterio.features import rasterize
from rasterio.warp import Resampling, calculate_default_transform, reproject
from scipy.ndimage import distance_transform_edt, map_coordinates
from shapely.geometry.base import BaseGeometry

MAX_CELLS = 25_000_000


class EngineError(ValueError):
    """An analysis cannot continue; the message is shown to the user."""


@dataclass(frozen=True)
class Grid:
    crs: CRS
    transform: Affine
    width: int
    height: int
    resolution: float
    mask: np.ndarray  # True where the cell centre is inside the study area
    study_area_m2: float  # planimetric polygon area in the grid CRS

    @property
    def shape(self) -> tuple[int, int]:
        return self.height, self.width

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return rasterio.transform.array_bounds(self.height, self.width, self.transform)

    @property
    def cell_area_m2(self) -> float:
        return abs(self.transform.a * self.transform.e)


def make_grid(study_area: BaseGeometry, resolution: float, buffer_m: float = 0,
              src_crs: str = "EPSG:4326") -> Grid:
    """Create a grid in the study area's UTM zone.

    ``buffer_m`` pads the grid so that features just outside the boundary count
    in distance calculations and slope has neighbours at the edge.
    """
    if resolution <= 0:
        raise EngineError("Raster resolution must be greater than zero.")
    if study_area is None or study_area.is_empty:
        raise EngineError("The workspace has no study area.")
    area = gpd.GeoSeries([study_area], crs=src_crs)
    crs = area.estimate_utm_crs()
    geom = area.to_crs(crs).iloc[0]
    west, south, east, north = geom.bounds
    west = np.floor((west - buffer_m) / resolution) * resolution
    north = np.ceil((north + buffer_m) / resolution) * resolution
    width = int(np.ceil((east + buffer_m - west) / resolution))
    height = int(np.ceil((north - south + buffer_m) / resolution))
    if width * height > MAX_CELLS:
        raise EngineError(
            f"{resolution:g} m resolution needs {width * height:,} cells; the limit is "
            f"{MAX_CELLS:,}. Use a coarser resolution or a smaller study area.")
    transform = Affine(resolution, 0, west, 0, -resolution, north)
    mask = rasterize([(geom, 1)], out_shape=(height, width), transform=transform,
                     fill=0, dtype="uint8").astype(bool)
    if not mask.any():
        raise EngineError("The study area is smaller than one raster cell.")
    return Grid(CRS(crs), transform, width, height, float(resolution), mask, float(geom.area))


def load_vector(path: str | Path, grid: Grid) -> gpd.GeoDataFrame:
    """Read vector features, reproject them and keep those touching the grid."""
    frame = gpd.read_file(path)
    if frame.crs is None:
        raise EngineError(f"{Path(path).name} has no coordinate reference system.")
    frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty].to_crs(grid.crs)
    west, south, east, north = grid.bounds
    return frame.cx[west:east, south:north]


def load_raster(path: str | Path, grid: Grid, categorical: bool = False) -> np.ndarray:
    """Reproject and align band 1 to the grid; NaN outside coverage or at NoData."""
    with rasterio.open(path) as src:
        if src.crs is None:
            raise EngineError(f"{Path(path).name} has no coordinate reference system.")
        source = src.read(1, masked=True).astype("float32").filled(np.nan)
        native, _, _ = calculate_default_transform(src.crs, grid.crs, src.width, src.height, *src.bounds)
        if categorical:
            method = Resampling.nearest
        elif abs(native.a) < grid.resolution / 1.5:
            method = Resampling.average  # aggregate instead of sampling a finer source
        else:
            method = Resampling.bilinear
        out = np.full(grid.shape, np.nan, dtype="float32")
        reproject(source, out, src_transform=src.transform, src_crs=src.crs, src_nodata=np.nan,
                  dst_transform=grid.transform, dst_crs=grid.crs, dst_nodata=np.nan, resampling=method)
    if not np.isfinite(out[grid.mask]).any():
        raise EngineError(f"{Path(path).name} has no valid cells inside the study area.")
    return out


def presence(frame: gpd.GeoDataFrame, grid: Grid, all_touched: bool = True) -> np.ndarray:
    """Boolean raster of cells touched by any feature."""
    if frame.empty:
        return np.zeros(grid.shape, dtype=bool)
    return rasterize(((g, 1) for g in frame.geometry), out_shape=grid.shape,
                     transform=grid.transform, fill=0, dtype="uint8",
                     all_touched=all_touched).astype(bool)


def distance(frame: gpd.GeoDataFrame, grid: Grid) -> np.ndarray:
    """Euclidean distance in metres from each cell centre to the nearest feature cell."""
    hit = presence(frame, grid)
    if not hit.any():
        raise EngineError("No features fall in or near the study area, so distance cannot be calculated.")
    return distance_transform_edt(~hit, sampling=grid.resolution).astype("float32")


MAX_REACH_M = 25_000


def distance_to(path: str | Path, grid: Grid, reach_m: float = 0) -> np.ndarray:
    """Distance to a dataset's features, looking ``reach_m`` beyond the grid.

    A class such as "2 to 20 km" is only right if features that far away are counted.
    """
    frame = gpd.read_file(path)
    if frame.crs is None:
        raise EngineError(f"{Path(path).name} has no coordinate reference system.")
    frame = frame[frame.geometry.notna() & ~frame.geometry.is_empty].to_crs(grid.crs)
    if frame.empty:
        raise EngineError("The dataset has no features, so distance cannot be calculated.")
    n = int(np.ceil(min(reach_m, MAX_REACH_M) / grid.resolution))
    while n and (grid.width + 2 * n) * (grid.height + 2 * n) > MAX_CELLS:
        n //= 2
    t = grid.transform @ Affine.translation(-n, -n)
    wide = Grid(grid.crs, t, grid.width + 2 * n, grid.height + 2 * n, grid.resolution,
                np.zeros((0, 0), dtype=bool), grid.study_area_m2)
    west, south, east, north = wide.bounds
    near = frame.cx[west:east, south:north]
    if not near.empty and presence(near, wide).any():
        return distance(near, wide)[n:n + grid.height, n:n + grid.width].copy()
    return far_distance(frame, grid)


def far_distance(frame: gpd.GeoDataFrame, grid: Grid, step_m: float = 500) -> np.ndarray:
    """Distance to features that all lie well outside the grid, sampled coarsely and interpolated."""
    k = max(1, int(step_m / grid.resolution))
    rows, cols = np.arange(0, grid.height + k, k), np.arange(0, grid.width + k, k)
    x, y = np.meshgrid(grid.transform.c + (cols + 0.5) * grid.transform.a, grid.transform.f + (rows + 0.5) * grid.transform.e)
    coarse = shapely.distance(shapely.points(x, y), frame.union_all())
    at = np.meshgrid(np.arange(grid.height) / k, np.arange(grid.width) / k, indexing="ij")
    return map_coordinates(coarse, at, order=1).astype("float32")


def attribute_raster(frame: gpd.GeoDataFrame, attribute: str, grid: Grid) -> tuple[np.ndarray, list[str] | None]:
    """Burn an attribute. Text values become codes; the code list is returned."""
    if attribute not in frame.columns:
        raise EngineError(f"Required attribute '{attribute}' is missing from the dataset.")
    frame = frame[frame[attribute].notna()]
    if frame.empty:
        raise EngineError(f"No feature with '{attribute}' falls in the study area.")
    labels: list[str] | None = None
    if frame[attribute].dtype.kind in "iuf":
        values = frame[attribute].astype(float)
    else:
        text = frame[attribute].astype(str)
        labels = sorted(text.unique())
        values = text.map({v: i for i, v in enumerate(labels)}).astype(float)
    raster = rasterize(zip(frame.geometry, values), out_shape=grid.shape, transform=grid.transform,
                       fill=np.nan, dtype="float32")
    return raster, labels


def slope_degrees(dem: np.ndarray, resolution: float) -> np.ndarray:
    """Slope by Horn's (1981) 3x3 method. NaN neighbours give NaN."""
    z = np.pad(dem.astype("float64"), 1, constant_values=np.nan)
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]
    d, f = z[1:-1, :-2], z[1:-1, 2:]
    g, h, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]
    dzdx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8 * resolution)
    dzdy = ((g + 2 * h + i) - (a + 2 * b + c)) / (8 * resolution)
    out = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
    out[~np.isfinite(dem)] = np.nan
    return out.astype("float32")
