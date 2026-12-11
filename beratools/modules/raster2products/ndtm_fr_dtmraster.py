"""
Copyright (C) 2025 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Description:
    Normalized DTM from a DTM raster, or from a folder of DTM rasters: the DTM minus the DTM smoothed
    by the mean or median of a circular moving window, so hummocks are positive and hollows negative
    (see beratools.modules.raster2products.algo_raster_smoothing). Pure Python: no R needed.

    The files of a folder are read as one mosaic, so the windows reach across the files' edges and
    the outputs join without seams: one output per file, on its grid, and optionally one merged output.
"""

import os
import queue
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import numba
import numpy as np
import psutil
import rasterio
from rasterio.transform import Affine
from rasterio.windows import Window

import beratools.modules.raster2products.algo_raster_smoothing as smoothing
import beratools.utility.spatial_common as sp_common
from beratools.core.tool_base import print_msg
from beratools.utility.tool_args import CallMode, determine_cpu_core_limit, to_bool

DTM_SUFFIXES = (".tif", ".tiff")
GRID_TOLERANCE = 1e-3  # of a cell: how far a file's corner may be off the mosaic's grid
# Reading the DTM files' headers: after the first, HEADER_PROBE files are opened one at a time and timed.
# If an open takes HEADER_SLOW_OPEN seconds or more on average, it waits mostly on the disk or the
# network (a network drive), so the rest are opened HEADER_THREADS at a time; a quick open (a local
# disk, ~3 ms) is slower on threads, which then mostly wait on each other's locks.
HEADER_PROBE = 8
HEADER_SLOW_OPEN = 0.010
HEADER_THREADS = 16
# GDAL lists a file's folder on every open, looking for sidecar files (.aux.xml, .ovr, .tfw, ...).
# In a folder of thousands of DTM tiles on an iSCSI drive that made each open take ~0.1 s, so the
# DTM files are opened without it, unless the first file reads differently without it (a sidecar
# matters, see sidecars_matter)
NO_READDIR = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}
OPEN_FILES = 256  # DTM files the mosaic keeps open, so each is opened about once in a run


def output_name(in_dtm, smooth_by, min_ws):
    """
    ndtm_<DTM name>_<Smooth_by>_<Min_ws>m.tif, with Min_ws written as R prints it (3, not 3.0).
    For a folder, the DTM name is the folder's name.
    """
    path = Path(in_dtm)
    name = path.name if path.is_dir() else path.stem
    return f"ndtm_{name}_{smooth_by}_{float(min_ws):.15g}m.tif"


def is_complete(path):
    """
    Whether path is a complete output of an earlier run, for skip_existing: a GeoTIFF whose last row
    reads. The outputs are written under a .partial name and renamed once complete, so this also
    catches a file cut short some other way (copied in part, say).
    """
    path = Path(path)
    if not path.is_file():
        return False
    try:
        with rasterio.Env(**NO_READDIR), rasterio.open(path) as src:
            src.read(1, window=Window(0, src.height - 1, src.width, 1))
        return True
    except (rasterio.errors.RasterioError, OSError):
        return False


def print_kept(kept, kind):
    """Print how many outputs of an earlier run skip_existing keeps, naming the first few."""
    shown = ", ".join(Path(p).name for p in kept[:3]) + (", ..." if len(kept) > 3 else "")
    print(f"Skipping {len(kept)} {kind}(s) complete from an earlier run ({shown}).", flush=True)


# Files of a DTM folder that aren't read as DTM tiles: this tool's outputs, partly written files,
# and the Merged_* mosaics the LiDAR tools write next to their tiles (Merged_TIN_DTM.tif), which
# would overlap every tile
LEFT_OUT_PREFIXES = ("ndtm_", "merged_")


def dtm_files(in_dtm):
    """
    The DTM file, or the GeoTIFFs of a folder in name order, leaving out this tool's outputs
    (ndtm_*), Merged_* mosaics and partly written files (*.partial.tif).
    """
    path = Path(in_dtm)
    if path.is_file():
        return [path]
    if not path.is_dir():
        raise FileNotFoundError(f"Cannot locate the DTM file or folder: {in_dtm}")
    tifs = sorted(f for f in path.iterdir() if f.is_file() and f.suffix.lower() in DTM_SUFFIXES)
    left_out = [f for f in tifs
                if f.name.lower().startswith(LEFT_OUT_PREFIXES) or ".partial." in f.name.lower()]
    files = [f for f in tifs if f not in left_out]
    if left_out:
        shown = ", ".join(f.name for f in left_out[:3]) + (", ..." if len(left_out) > 3 else "")
        print(f"Not read as DTM tiles: {len(left_out)} file(s) named ndtm_*, Merged_* or *.partial.tif "
              f"({shown}).", flush=True)
    if not files:
        raise FileNotFoundError(f"No DTM GeoTIFFs (*.tif) in the folder: {in_dtm}")
    return files


def _describe(path):
    with rasterio.open(path) as src:
        return src.crs, src.transform, src.nodata, src.mask_flag_enums, src.count, src.dtypes


def sidecars_matter(path):
    """
    Whether the DTM file reads differently (CRS, grid, no-data value or mask) when GDAL doesn't
    look for sidecar files next to it.
    """
    with_listing = _describe(path)
    with rasterio.Env(**NO_READDIR):
        return _describe(path) != with_listing


class Mosaic:
    """
    DTM files on one grid (same CRS and cell size, corners on the same grid), read as one raster.

    Each file's cells are a rectangle of rows and columns of the grid, counted from the first file's
    top-left corner. Where files overlap, the first file in name order wins: the value of a later
    file is used only where the earlier ones have none.
    """

    def __init__(self, files, gdal_env=None):
        self.files = [Path(f) for f in files]
        self.gdal_env = dict(gdal_env or {})  # GDAL options for opening the files (NO_READDIR)
        self._datasets = OrderedDict()  # the files kept open, by index, least recently read first
        headers = self._read_headers()
        self.crs, t0 = headers[0][0], headers[0][1]
        if t0.b != 0 or t0.d != 0 or t0.a <= 0 or t0.e >= 0:
            raise ValueError(f"The DTM must be north up, without rotation: {self.files[0].name}")
        self.res_x, self.res_y = t0.a, -t0.e
        self.left, self.top = t0.c, t0.f
        rects = []
        for f, (crs, t, height, width) in zip(self.files, headers):
            if crs != self.crs:
                raise ValueError(
                    f"{f.name} has another CRS than {self.files[0].name}; all DTM files must share one."
                )
            if t.b != 0 or t.d != 0 or not np.isclose(t.a, self.res_x, rtol=1e-6) \
                    or not np.isclose(-t.e, self.res_y, rtol=1e-6):
                raise ValueError(
                    f"{f.name} has other cells ({abs(t.a):g} x {abs(t.e):g}) than {self.files[0].name} "
                    f"({self.res_x:g} x {self.res_y:g}); all DTM files must share the cell size."
                )
            col = (t.c - self.left) / self.res_x
            row = (self.top - t.f) / self.res_y
            if abs(col - round(col)) > GRID_TOLERANCE or abs(row - round(row)) > GRID_TOLERANCE:
                raise ValueError(
                    f"{f.name} is not on the grid of {self.files[0].name}: its corner is off by a part "
                    "of a cell. Resample the DTM files onto one grid first."
                )
            rects.append((round(row), round(col), height, width))
        self.rects = np.array(rects, dtype=np.int64)  # row, col, height, width
        r0, c0 = self.rects[:, 0].min(), self.rects[:, 1].min()
        r1 = (self.rects[:, 0] + self.rects[:, 2]).max()
        c1 = (self.rects[:, 1] + self.rects[:, 3]).max()
        self.extent = (int(r0), int(c0), int(r1 - r0), int(c1 - c0))

    def _read_headers(self, threads=None):
        """
        Each file's CRS, transform, height and width, in the files' order. The first files are
        opened one at a time; if they are slow to open (a network drive), the rest are opened
        HEADER_THREADS at a time. threads (True or False) forces either way.
        """

        def header(f):
            with rasterio.Env(**self.gdal_env), rasterio.open(f) as src:
                return src.crs, src.transform, src.height, src.width

        n = len(self.files)
        if n == 1:
            return [header(self.files[0])]
        print(f"Reading the grids of {n} DTM files...", flush=True)
        step = max(1, n // 50)
        headers = []

        def add(h):
            headers.append(h)
            if len(headers) % step == 0 or len(headers) == n:
                print_msg("Reading DTM file grids", len(headers), n)

        # the first open also starts GDAL and PROJ up, so it isn't timed
        add(header(self.files[0]))
        start = time.perf_counter()
        for f in self.files[1 : HEADER_PROBE + 1]:
            add(header(f))
        probed = len(headers) - 1
        rest = self.files[HEADER_PROBE + 1 :]
        if threads is None:
            threads = probed > 0 and (time.perf_counter() - start) / probed >= HEADER_SLOW_OPEN
        if threads and len(rest) > 1:
            print(f"The DTM files are slow to open (a network drive?); reading {HEADER_THREADS} at a time.",
                  flush=True)
            with ThreadPoolExecutor(max_workers=HEADER_THREADS) as pool:
                for h in pool.map(header, rest):
                    add(h)
        else:
            for f in rest:
                add(header(f))
        return headers

    def _dataset(self, i):
        """File i, opened once and kept open (up to OPEN_FILES, closing the least recently read)."""
        src = self._datasets.pop(i, None)
        if src is None:
            with rasterio.Env(**self.gdal_env):
                src = rasterio.open(self.files[i])
            while len(self._datasets) >= OPEN_FILES:
                self._datasets.popitem(last=False)[1].close()
        self._datasets[i] = src
        return src

    def close(self):
        while self._datasets:
            self._datasets.popitem()[1].close()

    def transform_at(self, row, col):
        x, y = self.left + col * self.res_x, self.top - row * self.res_y
        return Affine(self.res_x, 0, x, 0, -self.res_y, y)

    def overlaps(self):
        """Pairs (i, j), i < j, of files whose cells overlap."""
        r0, c0 = self.rects[:, 0], self.rects[:, 1]
        r1, c1 = r0 + self.rects[:, 2], c0 + self.rects[:, 3]
        pairs = []
        for i in range(len(self.rects) - 1):
            j = np.arange(i + 1, len(self.rects))
            hit = (np.minimum(r1[i], r1[j]) > np.maximum(r0[i], r0[j])) & \
                  (np.minimum(c1[i], c1[j]) > np.maximum(c0[i], c0[j]))
            pairs += [(i, int(k)) for k in j[hit]]
        return pairs

    def read(self, row, col, height, width):
        """The cells of a window of the grid (float64, NaN for no value, also outside the files)."""
        out = np.full((height, width), np.nan)
        r0, c0 = self.rects[:, 0], self.rects[:, 1]
        top, left = np.maximum(r0, row), np.maximum(c0, col)
        bottom = np.minimum(r0 + self.rects[:, 2], row + height)
        right = np.minimum(c0 + self.rects[:, 3], col + width)
        for i in np.nonzero((bottom > top) & (right > left))[0]:  # in name order: the first wins
            h, w = int(bottom[i] - top[i]), int(right[i] - left[i])
            window = Window(int(left[i] - c0[i]), int(top[i] - r0[i]), w, h)
            part = self._dataset(i).read(1, window=window, masked=True)
            part = part.astype(np.float64).filled(np.nan)
            dest = out[top[i] - row : top[i] - row + h, left[i] - col : left[i] - col + w]
            empty = np.isnan(dest)
            dest[empty] = part[empty]
        return out


def _threads(processes):
    threads = determine_cpu_core_limit() if processes <= 0 else processes
    return max(1, min(threads, numba.config.NUMBA_NUM_THREADS))


# Tiles are smoothed in batches, in one parallel loop over all the batch's rows (smooth_rasters).
# A batch takes tiles until it has BATCH_ROWS_PER_THREAD rows for each thread: a 2000-cell tile
# already gives that to up to ~60 threads, so a laptop or a small machine smooths one tile at a
# time, and a machine with ~100 cores several tiles at once, keeping its threads busy. A batch
# holds at most BATCH_MEMORY_FRACTION of the free memory, at BYTES_PER_BATCH_CELL a cell (the tile,
# its packed copy, the smoothed and the normalized tile). Meanwhile the next tiles are read on one
# thread (up to one more batch's cells) and the smoothed ones written on another, so reading,
# smoothing and writing (compressing) overlap.
BATCH_ROWS_PER_THREAD = 32
BATCH_MEMORY_FRACTION = 0.25
BYTES_PER_BATCH_CELL = 40
WRITE_QUEUE = 16  # smoothed tiles waiting to be written (at most ~16 MB each)


def batch_limits(threads):
    """Rows and cells a batch of tiles is filled up to on this machine."""
    free = psutil.virtual_memory().available
    return threads * BATCH_ROWS_PER_THREAD, max(1, int(free * BATCH_MEMORY_FRACTION / BYTES_PER_BATCH_CELL))


def _read_ahead(read, jobs, max_cells):
    """(job, read(job)) for each job in order, read on a thread up to max_cells cells ahead."""
    cond = threading.Condition()
    items = deque()
    state = {"queued": 0, "done": False, "error": None, "stop": False}

    def run():
        try:
            for job in jobs:
                part = read(job)
                with cond:
                    while state["queued"] and state["queued"] + part.size > max_cells and not state["stop"]:
                        cond.wait()
                    if state["stop"]:
                        return
                    items.append((job, part))
                    state["queued"] += part.size
                    cond.notify_all()
        except BaseException as e:  # raised again in the main thread
            with cond:
                state["error"] = e
        finally:
            with cond:
                state["done"] = True
                cond.notify_all()

    reader = threading.Thread(target=run, name="ndtm-reader", daemon=True)
    reader.start()
    try:
        while True:
            with cond:
                while not items and not state["done"]:
                    cond.wait()
                if state["error"] is not None:
                    raise state["error"]
                if not items:
                    return
                job, part = items.popleft()
                state["queued"] -= part.size
                cond.notify_all()
            yield job, part
    finally:
        with cond:
            state["stop"] = True
            cond.notify_all()
        reader.join()


def _overlap(a, b):
    """The rectangle (row, col, height, width) two rectangles share, or None."""
    top, left = max(a[0], b[0]), max(a[1], b[1])
    bottom, right = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (top, left, bottom - top, right - left) if bottom > top and right > left else None


def _write_outputs(mosaic, targets, kernel, smooth_by, tile_size, threads, progress, grids=None):
    """
    Write the normalized DTM of each target (a rectangle row, col, height, width of the mosaic,
    and its output file), in tiles read with a buffer of the window's reach and smoothed in batches
    (see batch_limits). grids are the rectangles tiled, each with the targets its tiles are written
    into (by default each target's own rectangle, into it alone): a tile is smoothed once and
    written into each of its targets it overlaps, so one tiling of the mosaic's extent writes the
    merged output and the per-file outputs together. Each output is written under a .partial name
    and renamed once complete, so a stopped run leaves no cut-short file under the name; an output
    with no values isn't written. Returns, for each target, whether it was written.
    """
    buf_y, buf_x = kernel.shape[0] // 2, kernel.shape[1] // 2
    if grids is None:
        grids = [(rect, [t]) for t, (rect, _) in enumerate(targets)]
    jobs = []  # (row, col, height, width of the tile in the mosaic, [(target, shared rectangle)])
    for (row, col, height, width), into in grids:
        for r in range(row, row + height, tile_size):
            for c in range(col, col + width, tile_size):
                tile = (r, c, min(tile_size, row + height - r), min(tile_size, col + width - c))
                outs = [(t, part) for t in into if (part := _overlap(tile, targets[t][0]))]
                jobs.append((*tile, outs))
    remaining = [0] * len(targets)
    for job in jobs:
        for t, _ in job[4]:
            remaining[t] += 1
    has_values = [False] * len(targets)
    written = [False] * len(targets)
    open_outputs = {}  # target -> (dataset, .partial path)
    max_rows, max_cells = batch_limits(threads)

    def read(job):
        r, c, h, w, _ = job
        return mosaic.read(r - buf_y, c - buf_x, h + 2 * buf_y, w + 2 * buf_x)

    def open_output(t):
        (row, col, height, width), out_file = targets[t]
        profile = dict(
            driver="GTiff", width=width, height=height, count=1, dtype="float32", crs=mosaic.crs,
            transform=mosaic.transform_at(row, col), nodata=np.nan, compress="deflate", predictor=3,
            tiled=True, blockxsize=256, blockysize=256, BIGTIFF="IF_SAFER",
        )
        partial = out_file.with_name(out_file.stem + ".partial.tif")
        dst = rasterio.open(partial, "w", **profile)
        dst.set_band_description(1, "ndtm")
        open_outputs[t] = (dst, partial)

    def write(job, values):
        r, c, _, _, outs = job
        for t, (pr, pc, ph, pw) in outs:
            if t not in open_outputs:
                open_output(t)
            row, col = targets[t][0][:2]
            part = values[pr - r : pr - r + ph, pc - c : pc - c + pw]
            open_outputs[t][0].write(part, 1, window=Window(pc - col, pr - row, pw, ph))
            remaining[t] -= 1
            if remaining[t] == 0:
                dst, partial = open_outputs.pop(t)
                dst.close()
                if has_values[t]:
                    os.replace(partial, targets[t][1])
                    written[t] = True
                    print(f"Normalized DTM saved to: {targets[t][1].as_posix()}", flush=True)
                else:
                    partial.unlink()
        progress()

    # the smoothed tiles are written on a thread, in order, while the next batch is smoothed
    to_write = queue.Queue(maxsize=WRITE_QUEUE)
    writer_error = []

    def writer():
        try:
            while True:
                item = to_write.get()
                if item is None:
                    return
                write(*item)
        except BaseException as e:  # raised again in the main thread
            writer_error.append(e)
            while to_write.get() is not None:  # let the main thread finish putting
                pass

    def put(item):
        while True:
            if writer_error:
                raise writer_error[0]
            try:
                to_write.put(item, timeout=0.5)
                return
            except queue.Full:
                pass

    writing = threading.Thread(target=writer, name="ndtm-writer", daemon=True)
    writing.start()
    batch = []

    def flush():
        ndtms = smoothing.normalized_rasters([part for _, part in batch], kernel, smooth_by)
        for (job, _), ndtm in zip(batch, ndtms):
            h, w = job[2], job[3]
            put((job, ndtm[buf_y : buf_y + h, buf_x : buf_x + w].astype(np.float32)))
        batch.clear()

    try:
        try:
            with closing(_read_ahead(read, jobs, max_cells)) as tiles:
                rows = cells = 0
                for job, part in tiles:
                    r, c, h, w, outs = job
                    core = part[buf_y : buf_y + h, buf_x : buf_x + w]
                    if np.isnan(core).all():
                        put((job, np.full((h, w), np.nan, dtype=np.float32)))
                        continue
                    for t, (pr, pc, ph, pw) in outs:
                        if not has_values[t]:
                            has_values[t] = not np.isnan(
                                core[pr - r : pr - r + ph, pc - c : pc - c + pw]
                            ).all()
                    if batch and cells + part.size > max_cells:
                        flush()
                        rows = cells = 0
                    batch.append((job, part))
                    rows += part.shape[0]
                    cells += part.size
                    if rows >= max_rows:
                        flush()
                        rows = cells = 0
                if batch:
                    flush()
        finally:
            to_write.put(None)
            writing.join()
        if writer_error:
            raise writer_error[0]
    finally:
        for dst, partial in open_outputs.values():  # a run that stopped
            dst.close()
            partial.unlink(missing_ok=True)
    return written


def ndtm_fr_dtmraster(
    in_dtm,
    out_folder,
    Smooth_by="mean",
    Min_ws=3.0,
    merge_output=False,
    tile_size=2000,
    skip_existing=False,
    processes=0,
    call_mode=CallMode.CLI,
    log_level="INFO",
    **kwargs,
):
    """
    Normalized DTM from a DTM raster, or from a folder of DTM rasters.

    Args:
        in_dtm: DTM raster (GeoTIFF, or a GDAL .vrt of DTM tiles) in a projected CRS, or a folder of
            DTM GeoTIFFs on one grid (same CRS and cell size), read as one mosaic; where files
            overlap, the first in name order wins
        out_folder: folder for the output(s)
        Smooth_by: 'mean' or 'median' of the cells in the window
        Min_ws: the window's diameter in metres, converted to the DTM's map units
        merge_output: for a folder, also write one merged output, besides the one per file
        tile_size: cells per side of the square tiles the DTM is processed in; each tile is read
            with a buffer of the window's radius, so the tiles give the same values as the whole
            DTM at once
        skip_existing: keep the outputs a run that stopped left complete (see is_complete) and
            make only the others; run with the same DTM, as the names record Smooth_by and Min_ws
            but not a change to the DTM files
        processes: threads that smooth each tile (0: all CPU cores but one)

    Returns:
        The list of the paths of the outputs, ndtm_<DTM name>_<Smooth_by>_<Min_ws>m.tif in
        out_folder: one per DTM file, on its grid, and with merge_output first one for the folder
        (named after it), those kept by skip_existing included. Each tile is smoothed once and
        written into every output it overlaps.
    """
    if Smooth_by not in smoothing.SMOOTH_BY:
        raise ValueError(f"Smooth_by must be 'mean' or 'median', got {Smooth_by!r}")
    Min_ws = float(Min_ws)
    if not Min_ws > 0:
        raise ValueError(f"Min_ws must be a window size in metres above 0, got {Min_ws}")
    merge_output = to_bool(merge_output)
    skip_existing = to_bool(skip_existing)
    tile_size = max(1, int(tile_size))
    files = dtm_files(in_dtm)
    is_folder = Path(in_dtm).is_dir()

    gdal_env = NO_READDIR
    if sidecars_matter(files[0]):
        print(f"{files[0].name} reads differently without its sidecar files (.aux.xml, .tfw, ...), so GDAL "
              "looks for them on every open, which is slower in a large folder.", flush=True)
        gdal_env = {}
    mosaic = Mosaic(files, gdal_env)
    if mosaic.crs is None or not mosaic.crs.is_projected:
        raise ValueError(
            "The DTM's CRS is not projected (or unknown), so a window in metres can't be converted "
            "to its units. Project the DTM first."
        )
    unit_m = mosaic.crs.linear_units_factor[1]  # metres per map unit
    radius = Min_ws / 2 / unit_m
    # a radius of at least one cell each way, so the circle is at least 3 cells across
    cell = max(mosaic.res_x, mosaic.res_y)
    if sp_common.window_reach(radius) / cell < 1:
        raise ValueError(
            f"A {Min_ws:g} m window is under 3 cells across at the DTM's {round(cell * unit_m, 3)} m cells; "
            f"use a window of at least {round(2 * cell * unit_m, 3)} m."
        )
    kernel = sp_common.circle_kernel(radius, mosaic.res_x, mosaic.res_y)
    threads = _threads(int(processes))
    numba.set_num_threads(threads)

    out_dir = Path(out_folder)
    grids = None  # each target tiled on its own
    if not is_folder:
        targets = [(mosaic.extent, out_dir / output_name(files[0], Smooth_by, Min_ws))]
    else:
        targets = [(tuple(int(v) for v in rect), out_dir / output_name(f, Smooth_by, Min_ws))
                   for f, rect in zip(files, mosaic.rects)]
        names = [t[1].name.lower() for t in targets]
        if len(set(names)) < len(names):
            raise ValueError("Two DTM files have the same name apart from the extension; rename one.")
        if merge_output:
            # the merged output and the per-file ones, from one tiling of the mosaic's extent
            merged = out_dir / output_name(in_dtm, Smooth_by, Min_ws)
            if merged.name.lower() in names:
                raise ValueError(f"A DTM file gives the merged output's name, {merged.name}; rename it.")
            targets.insert(0, (mosaic.extent, merged))
            grids = [(mosaic.extent, list(range(len(targets))))]

    print("Generating the normalized DTM...", flush=True)
    if is_folder:
        print(f"{len(files)} DTM file(s) in {Path(in_dtm).as_posix()}, read as one mosaic of "
              f"{mosaic.extent[2]} x {mosaic.extent[3]} cells; writing "
              f"{'one merged output and one per file' if merge_output else 'one output per file'}.",
              flush=True)
        pairs = mosaic.overlaps()
        if pairs:
            shown = ", ".join(f"{files[i].name} and {files[j].name}" for i, j in pairs[:3])
            shown += ", ..." if len(pairs) > 3 else ""
            print(
                f"Warning! {len(pairs)} pair(s) of DTM files overlap ({shown}). "
                "Where they overlap, the first file in name order wins: a later file's value is used only "
                "where the earlier ones have none.",
                flush=True,
            )
    print(
        f"Smoothing by the {Smooth_by} of a {Min_ws:g} m circular window "
        f"({kernel.shape[1]} x {kernel.shape[0]} cells, {int(kernel.sum())} in the circle) on cells of "
        f"{round(mosaic.res_x * unit_m, 3)} x {round(mosaic.res_y * unit_m, 3)} m, in tiles of "
        f"{tile_size} x {tile_size} cells with {threads} thread(s), smoothed in batches of up to "
        f"{batch_limits(threads)[0]} rows of tiles while the next tiles are read...",
        flush=True,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    # the partly written outputs of a run that stopped
    for left in out_dir.glob("ndtm_*.partial.tif"):
        print(f"Removing a partly written file of a run that stopped: {left.name}", flush=True)
        left.unlink()

    all_outputs = [out_file for _, out_file in targets]
    kept = set()
    if skip_existing:
        print("Checking which outputs of an earlier run are complete...", flush=True)
        kept = {out_file for out_file in all_outputs if is_complete(out_file)}
        if kept:
            print_kept([f for f in all_outputs if f in kept], "normalized DTM")
        merged_left = merge_output and is_folder and targets[0][1] not in kept
        targets = [t for t in targets if t[1] not in kept]
        # the merged output takes the tiling of the mosaic's extent, and the per-file outputs left
        # come from that same tiling; without it, each output left is tiled on its own
        grids = [(mosaic.extent, list(range(len(targets))))] if merged_left else None

    ok_targets = []
    if targets:
        total = sum(-(-rect[2] // tile_size) * -(-rect[3] // tile_size)
                    for rect, _ in (grids or targets))
        done = [0]

        def progress():
            done[0] += 1
            print_msg("Normalized DTM tiles", done[0], total)

        try:
            ok_targets = _write_outputs(mosaic, targets, kernel, Smooth_by, tile_size, threads, progress,
                                        grids)
        finally:
            mosaic.close()
    else:
        mosaic.close()
        print("All the outputs are complete from an earlier run; nothing to do.", flush=True)
    made = {out_file for (_, out_file), ok in zip(targets, ok_targets) if ok}
    written = [f.as_posix() for f in all_outputs if f in kept or f in made]
    if len(all_outputs) > 1:
        for (_, out_file), ok in zip(targets, ok_targets):
            if not ok:
                print(f"Warning! {out_file.name} isn't written: its DTM file has no values.", flush=True)
    if not written:
        raise ValueError("The DTM has no values, so no normalized DTM can be made.")
    return written


if __name__ == "__main__":
    from beratools.utility.tool_args import compose_tool_kwargs

    start_time = time.time()
    print("Checking input parameters....")
    kwargs = compose_tool_kwargs("ndtm_fr_dtmraster")
    ndtm_fr_dtmraster(**kwargs)
    print("Normalized DTM is done in {} seconds".format(round(time.time() - start_time, 5)))
