"""
Copyright (C) 2026 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Description:
    Canopy height model from a DSM and a DTM raster, or from folders of them: the DSM minus the DTM,
    with heights under 0 set to 0. Pure Python: no R needed.

    The DSM and the DTM needn't share a grid: the DTM is resampled onto each DSM file's grid
    (bilinear, or the average where the DTM's cells are smaller than the DSM's) and reprojected
    when its CRS differs, so the CHM has the DSM's cells. A folder of DTM files is read as one mosaic
    (see ndtm_fr_dtmraster.Mosaic), so the DSM files and the DTM files can be tiled differently.
"""

import math
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import array_bounds
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window

from beratools.core.tool_base import print_msg
from beratools.modules.raster2products.ndtm_fr_dtmraster import (
    NO_READDIR,
    Mosaic,
    is_complete,
    print_kept,
    sidecars_matter,
)
from beratools.utility.tool_args import CallMode, determine_cpu_core_limit, to_bool

RASTER_SUFFIXES = (".tif", ".tiff")
# Files of a DSM or DTM folder that aren't read as inputs: this tool's outputs, the Merged_* mosaics
# the LiDAR tools write next to their tiles (which would overlap every tile), and partly written files
LEFT_OUT_PREFIXES = ("chm_", "merged_")
DTM_MARGIN = 2  # DTM cells read beyond a DSM window on each side, for the resampling's neighbours
# Heights more than LOW_HEIGHT under 0 (in the DSM's units, taken as metres) mean the DTM is above
# the DSM there. A few such cells come from noise or edges (warned at WARN_LOW_SHARE of the cells);
# on most cells (FAIL_LOW_SHARE) the two don't measure from the same datum or in the same units, or
# they are swapped.
LOW_HEIGHT = 1.0
WARN_LOW_SHARE = 0.01
FAIL_LOW_SHARE = 0.5
TALL_MEDIAN = 60.0  # a median height above this is taller than nearly any canopy: a datum or unit mix-up
WARN_COVERAGE = 0.95  # warn when the DTM is under less than this share of a DSM file's cells
HIST_BINS = np.arange(0.0, 500.5, 0.5)  # for the median height of each CHM, without keeping the cells


def raster_files(path, kind):
    """
    The raster file, or the GeoTIFFs of a folder in name order. In a folder, files named chm_*,
    Merged_* or *.partial.tif are left out, and when some files are tagged with the kind (*_DSM.tif
    or *_DTM.tif, as Generate CHM and DSM from LiDAR Data writes both into one folder), only those
    are read.
    """
    path = Path(path)
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise FileNotFoundError(f"Cannot locate the {kind} file or folder: {path}")
    tifs = sorted(f for f in path.iterdir() if f.is_file() and f.suffix.lower() in RASTER_SUFFIXES)
    left_out = [f for f in tifs
                if f.name.lower().startswith(LEFT_OUT_PREFIXES) or ".partial." in f.name.lower()]
    files = [f for f in tifs if f not in left_out]
    if left_out:
        shown = ", ".join(f.name for f in left_out[:3]) + (", ..." if len(left_out) > 3 else "")
        print(f"Not read as {kind} tiles: {len(left_out)} file(s) named chm_*, Merged_* or *.partial.tif "
              f"({shown}).", flush=True)
    tagged = [f for f in files if f.stem.lower().endswith(f"_{kind.lower()}")]
    if tagged and len(tagged) < len(files):
        print(f"Reading only the {len(tagged)} file(s) named *_{kind}.tif in {path.name}, not the other "
              f"{len(files) - len(tagged)}.", flush=True)
        files = tagged
    if not files:
        raise FileNotFoundError(f"No {kind} GeoTIFFs (*.tif) in the folder: {path}")
    return files


def output_name(dsm_file):
    """The CHM's name for a DSM file: chm_<DSM file name>.tif."""
    return f"chm_{Path(dsm_file).stem}.tif"


def _open_dtm(in_dtm):
    files = raster_files(in_dtm, "DTM")
    gdal_env = NO_READDIR
    if sidecars_matter(files[0]):
        gdal_env = {}
    mosaic = Mosaic(files, gdal_env)
    if mosaic.crs is None:
        mosaic.close()
        raise ValueError(f"The DTM has no CRS, so it can't be placed under the DSM: {files[0].name}")
    return files, mosaic


def _dtm_bounds(mosaic):
    """The mosaic's extent as (left, bottom, right, top) in its CRS."""
    r0, c0, h, w = mosaic.extent
    return array_bounds(h, w, mosaic.transform_at(r0, c0))


def _dtm_window(mosaic, bounds):
    """
    The rectangle (row, col, height, width) of the mosaic's grid that covers bounds (in its CRS) with
    DTM_MARGIN cells to spare, cut to the mosaic's extent, or None where they don't meet.
    """
    left, bottom, right, top = bounds
    col0 = math.floor((left - mosaic.left) / mosaic.res_x) - DTM_MARGIN
    col1 = math.ceil((right - mosaic.left) / mosaic.res_x) + DTM_MARGIN
    row0 = math.floor((mosaic.top - top) / mosaic.res_y) - DTM_MARGIN
    row1 = math.ceil((mosaic.top - bottom) / mosaic.res_y) + DTM_MARGIN
    r0, c0, h, w = mosaic.extent
    row0, col0 = max(row0, r0), max(col0, c0)
    row1, col1 = min(row1, r0 + h), min(col1, c0 + w)
    if row1 <= row0 or col1 <= col0:
        return None
    return row0, col0, row1 - row0, col1 - col0


def _dtm_cell_in_dsm_units(mosaic, dsm_crs):
    """The DTM's cell size measured in the DSM's CRS (its average over the mosaic's extent)."""
    left, bottom, right, top = _dtm_bounds(mosaic)
    if dsm_crs != mosaic.crs:
        left, bottom, right, top = transform_bounds(mosaic.crs, dsm_crs, left, bottom, right, top,
                                                    densify_pts=21)
    _, _, h, w = mosaic.extent
    return min((right - left) / w, (top - bottom) / h)


def _write_chm(dsm_file, mosaic, out_file, tile_size, threads):
    """
    Write the CHM of one DSM file on its grid, in windows of at most tile_size cells per side (fewer
    where the DTM's cells are smaller, so its part of a window stays about as large). Returns a dict
    of the cells counted: 'dsm' with a DSM value, 'chm' with both a DSM and a DTM value, 'low' more
    than LOW_HEIGHT under 0, and 'hist', the heights' histogram over HIST_BINS.
    """
    counts = {"dsm": 0, "chm": 0, "low": 0, "hist": np.zeros(len(HIST_BINS) - 1, dtype=np.int64)}
    with rasterio.Env(**NO_READDIR), rasterio.open(dsm_file) as dsm:
        dsm_cell = min(abs(dsm.res[0]), abs(dsm.res[1]))
        dtm_cell = _dtm_cell_in_dsm_units(mosaic, dsm.crs)
        # The average of the DTM cells a DSM cell holds, where they are smaller; else bilinear
        resampling = Resampling.average if dtm_cell < dsm_cell / 1.5 else Resampling.bilinear
        step = max(1, min(tile_size, int(tile_size * dtm_cell / dsm_cell)))
        profile = dict(
            driver="GTiff", width=dsm.width, height=dsm.height, count=1, dtype="float32", crs=dsm.crs,
            transform=dsm.transform, nodata=np.nan, compress="deflate", predictor=3,
            tiled=True, blockxsize=256, blockysize=256, BIGTIFF="IF_SAFER",
        )
        partial = out_file.with_name(out_file.stem + ".partial.tif")
        try:
            with rasterio.open(partial, "w", **profile) as dst:
                dst.set_band_description(1, "chm")
                for row in range(0, dsm.height, step):
                    for col in range(0, dsm.width, step):
                        win = Window(col, row, min(step, dsm.width - col), min(step, dsm.height - row))
                        chm = _chm_window(dsm, win, mosaic, resampling, threads, counts)
                        dst.write(chm, 1, window=win)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
    return counts, partial, resampling


def _chm_window(dsm, win, mosaic, resampling, threads, counts):
    """The CHM (float32, NaN for no value) of a window of the DSM, adding its cells to counts."""
    surface = dsm.read(1, window=win, masked=True).astype(np.float32).filled(np.nan)
    chm = np.full(surface.shape, np.nan, dtype=np.float32)
    has_dsm = ~np.isnan(surface)
    if not has_dsm.any():
        return chm
    counts["dsm"] += int(has_dsm.sum())
    transform = dsm.window_transform(win)
    bounds = array_bounds(win.height, win.width, transform)
    if dsm.crs != mosaic.crs:
        bounds = transform_bounds(dsm.crs, mosaic.crs, *bounds, densify_pts=21)
    rect = _dtm_window(mosaic, bounds)
    if rect is None:
        return chm
    terrain_src = mosaic.read(*rect)
    if np.isnan(terrain_src).all():
        return chm
    terrain = np.full(surface.shape, np.nan, dtype=np.float32)
    reproject(
        source=terrain_src.astype(np.float32), destination=terrain,
        src_transform=mosaic.transform_at(rect[0], rect[1]), src_crs=mosaic.crs, src_nodata=np.nan,
        dst_transform=transform, dst_crs=dsm.crs, dst_nodata=np.nan,
        resampling=resampling, num_threads=threads,
    )
    chm = surface - terrain
    valid = ~np.isnan(chm)
    heights = chm[valid]
    counts["chm"] += heights.size
    counts["low"] += int((heights < -LOW_HEIGHT).sum())
    counts["hist"] += np.histogram(np.clip(heights, 0, HIST_BINS[-1]), bins=HIST_BINS)[0]
    chm[valid & (chm < 0)] = 0
    return chm


def _median(hist):
    """The median height from a histogram over HIST_BINS (to the bin's middle)."""
    cumulative = np.cumsum(hist)
    i = int(np.searchsorted(cumulative, cumulative[-1] / 2))
    return float((HIST_BINS[i] + HIST_BINS[i + 1]) / 2)


def chm_fr_dsm_dtm(
    in_dsm,
    in_dtm,
    out_folder,
    tile_size=2000,
    skip_existing=False,
    processes=0,
    call_mode=CallMode.CLI,
    log_level="INFO",
    **kwargs,
):
    """
    Canopy height model from a DSM and a DTM raster, or from folders of them.

    Args:
        in_dsm: DSM raster, or a folder of DSM GeoTIFFs; each gives one CHM on its grid
        in_dtm: DTM raster (GeoTIFF, or a GDAL .vrt), or a folder of DTM GeoTIFFs on one grid (same
            CRS and cell size), read as one mosaic. It needn't share the DSM's grid or CRS: it is
            resampled onto each DSM file's grid.
        out_folder: folder for the outputs
        tile_size: cells per side of the windows each DSM file is processed in
        skip_existing: keep the CHMs a run that stopped left complete (see
            ndtm_fr_dtmraster.is_complete) and make only the others; run with the same inputs, as
            the names hold only the DSM file's name
        processes: threads that resample the DTM (0: all CPU cores but one)

    Returns:
        The list of the paths of the CHMs, chm_<DSM file name>.tif in out_folder, one per DSM file
        the DTM lies under, those kept by skip_existing included.
    """
    tile_size = max(1, int(tile_size))
    skip_existing = to_bool(skip_existing)
    threads = determine_cpu_core_limit() if int(processes) <= 0 else int(processes)
    dsm_files = raster_files(in_dsm, "DSM")
    out_dir = Path(out_folder)
    names = [output_name(f).lower() for f in dsm_files]
    if len(set(names)) < len(names):
        raise ValueError("Two DSM files have the same name apart from the extension; rename one.")
    dtm_list, mosaic = _open_dtm(in_dtm)
    try:
        same = {f.resolve() for f in dsm_files} & {f.resolve() for f in dtm_list}
        if same:
            raise ValueError(f"The same file is given as the DSM and the DTM: {sorted(same)[0].name}")
        print(f"Generating the CHM from {len(dsm_files)} DSM file(s) and {len(dtm_list)} DTM file(s)...",
              flush=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        for left in out_dir.glob("chm_*.partial.tif"):
            print(f"Removing a partly written file of a run that stopped: {left.name}", flush=True)
            left.unlink()
        kept = []
        if skip_existing:
            print("Checking which outputs of an earlier run are complete...", flush=True)
            kept = [out_dir / output_name(f) for f in dsm_files if is_complete(out_dir / output_name(f))]
            if kept:
                print_kept(kept, "CHM")
        dtm_bounds = _dtm_bounds(mosaic)
        written, skipped = [], []
        for n, dsm_file in enumerate(dsm_files, 1):
            print_msg("CHM from DSM files", n - 1, len(dsm_files))
            if out_dir / output_name(dsm_file) in kept:
                written.append((out_dir / output_name(dsm_file)).as_posix())
                continue
            with rasterio.Env(**NO_READDIR), rasterio.open(dsm_file) as src:
                if src.crs is None:
                    raise ValueError(
                        f"The DSM has no CRS, so the DTM can't be placed under it: {dsm_file.name}"
                    )
                bounds = src.bounds
                if src.crs != mosaic.crs:
                    bounds = transform_bounds(src.crs, mosaic.crs, *bounds, densify_pts=21)
            if not (bounds[0] < dtm_bounds[2] and dtm_bounds[0] < bounds[2]
                    and bounds[1] < dtm_bounds[3] and dtm_bounds[1] < bounds[3]):
                skipped.append(dsm_file.name)
                continue
            out_file = out_dir / output_name(dsm_file)
            counts, partial, resampling = _write_chm(dsm_file, mosaic, out_file, tile_size, threads)
            if counts["chm"] == 0:
                partial.unlink()
                skipped.append(dsm_file.name)
                continue
            low = counts["low"] / counts["chm"]
            if low > FAIL_LOW_SHARE:
                partial.unlink()
                raise ValueError(
                    f"The DTM is more than {LOW_HEIGHT:g} m above the DSM on {low:.0%} of the cells of "
                    f"{dsm_file.name}: the two don't measure from the same vertical datum or in the same "
                    "units, or the DSM and the DTM are swapped."
                )
            partial.replace(out_file)
            written.append(out_file.as_posix())
            print(f"CHM saved to: {out_file.as_posix()} (DTM resampled by {resampling.name})", flush=True)
            coverage = counts["chm"] / counts["dsm"]
            if coverage < WARN_COVERAGE:
                print(f"Warning! The DTM lies under only {coverage:.0%} of the cells of {dsm_file.name} that "
                      "have a value; the CHM has no value elsewhere.", flush=True)
            if low > WARN_LOW_SHARE:
                print(f"Warning! The DTM is more than {LOW_HEIGHT:g} m above the DSM on {low:.1%} of the "
                      f"cells of {dsm_file.name}; they are set to 0. Check that both measure from one "
                      "vertical datum.",
                      flush=True)
            median = _median(counts["hist"])
            if median > TALL_MEDIAN:
                print(f"Warning! The CHM of {dsm_file.name} has a median height of {median:g}, taller than "
                      "nearly any canopy: check that the DSM and the DTM share the vertical datum and units.",
                      flush=True)
        print_msg("CHM from DSM files", len(dsm_files), len(dsm_files))
    finally:
        mosaic.close()
    if skipped:
        shown = ", ".join(skipped[:3]) + (", ..." if len(skipped) > 3 else "")
        print(f"Warning! No CHM for {len(skipped)} DSM file(s) the DTM isn't under ({shown}).", flush=True)
    if not written:
        raise ValueError("The DTM lies under none of the DSM's cells, so no CHM can be made.")
    return written


if __name__ == "__main__":
    from beratools.utility.tool_args import compose_tool_kwargs

    start_time = time.time()
    print("Checking input parameters....")
    kwargs = compose_tool_kwargs("chm_fr_dsm_dtm")
    chm_fr_dsm_dtm(**kwargs)
    print("CHM is done in {} seconds".format(round(time.time() - start_time, 5)))
