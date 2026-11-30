"""
Copyright (C) 2025 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Description:
    Smoothing a raster by the mean or median of a circular moving window, and the normalized raster
    (the raster minus the smoothed raster). smooth_raster smooths any one-band raster the same way as
    smooth_raster in r_scripts_collection.r (used by the hummock/hollow tool).

    Cells with no value (NaN) are left out of the window, and so are cells beyond the array's
    edges: near an edge the window holds only the real neighbours. Cells with no value stay NaN.
    The loops run in parallel on numba's threads (see numba.set_num_threads). smooth_rasters smooths
    several rasters (tiles) in one parallel loop over all their rows, so a batch of tiles keeps many
    threads busy; it runs one parallel loop at a time, so it works with any numba threading layer.
"""

import numba
import numpy as np

# Moved to the frame's shared helpers; imported here so old imports keep working
from beratools.utility.spatial_common import RADIUS_SLACK, circle_kernel, window_reach  # noqa: F401

SMOOTH_BY = ("mean", "median")


@numba.njit(inline="always")
def _full_row(tile, out, r, dy, dx, median, buf):
    """Row r of a tile: the mean or median of the window's values, gathered for every cell."""
    rows, cols = tile.shape
    for c in range(cols):
        if np.isnan(tile[r, c]):
            continue
        m = 0
        total = 0.0
        for k in range(dy.size):
            rr = r + dy[k]
            cc = c + dx[k]
            if 0 <= rr < rows and 0 <= cc < cols:
                v = tile[rr, cc]
                if not np.isnan(v):
                    buf[m] = v
                    total += v
                    m += 1
        # the median of an even count is the mean of the two middle values, as R's median
        out[r, c] = np.median(buf[:m]) if median else total / m


@numba.njit(inline="always")
def _insertion_sort(a, n):
    for i in range(1, n):
        v = a[i]
        j = i - 1
        while j >= 0 and a[j] > v:
            a[j + 1] = a[j]
            j -= 1
        a[j + 1] = v


@numba.njit(inline="always")
def _sliding_median_row(tile, out, r, dys, lo, hi, win, tmp, add, rem):
    """
    Row r of a tile: the median of the window, sliding it along the row. The window's values are
    kept sorted, and moving one cell east only the cells leaving its west edge (column lo of each
    window row) and entering its east edge (column hi) change. These few are sorted and merged into
    the window in one pass, instead of finding the median of all the window's values for every cell.
    The window's rows must be contiguous spans of columns (as a circle's are). Same values as
    _full_row.
    """
    rows, cols = tile.shape
    nk = dys.size
    # the window of the row's first cell
    m = 0
    for k in range(nk):
        rr = r + dys[k]
        if rr < 0 or rr >= rows:
            continue
        for cc in range(max(0, lo[k]), min(cols - 1, hi[k]) + 1):
            v = tile[rr, cc]
            if not np.isnan(v):
                win[m] = v
                m += 1
    win[:m].sort()
    for c in range(cols):
        if c > 0:
            na = 0
            nr = 0
            for k in range(nk):
                rr = r + dys[k]
                if rr < 0 or rr >= rows:
                    continue
                cr = c - 1 + lo[k]  # leaves the window
                if 0 <= cr < cols:
                    v = tile[rr, cr]
                    if not np.isnan(v):
                        rem[nr] = v
                        nr += 1
                ca = c + hi[k]  # enters it
                if 0 <= ca < cols:
                    v = tile[rr, ca]
                    if not np.isnan(v):
                        add[na] = v
                        na += 1
            if na > 0 or nr > 0:
                _insertion_sort(add, na)
                _insertion_sort(rem, nr)
                # merge: the window without rem, with add, sorted
                i = 0
                j = 0
                p = 0
                t = 0
                while i < m:
                    v = win[i]
                    if j < nr and v == rem[j]:
                        j += 1
                        i += 1
                        continue
                    while p < na and add[p] <= v:
                        tmp[t] = add[p]
                        t += 1
                        p += 1
                    tmp[t] = v
                    t += 1
                    i += 1
                while p < na:
                    tmp[t] = add[p]
                    t += 1
                    p += 1
                win, tmp = tmp, win
                m = t
        if m > 0 and not np.isnan(tile[r, c]):
            # the median of an even count is the mean of the two middle values, as R's median
            h = m // 2
            out[r, c] = win[h] if m % 2 == 1 else (win[h - 1] + win[h]) / 2


@numba.njit(parallel=True, nogil=True, cache=True)
def _smooth_tiles_full(data, offsets, heights, widths, row_start, dy, dx, median):
    """
    The tiles (packed one after another in data) smoothed cell by cell, in one parallel loop
    over all the tiles' rows.
    """
    out = np.full(data.size, np.nan)
    for task in numba.prange(row_start[-1]):
        k = np.searchsorted(row_start, task, side="right") - 1
        h, w, o = heights[k], widths[k], offsets[k]
        buf = np.empty(dy.size)
        tile = data[o : o + h * w].reshape((h, w))
        _full_row(tile, out[o : o + h * w].reshape((h, w)), task - row_start[k], dy, dx, median, buf)
    return out


@numba.njit(parallel=True, nogil=True, cache=True)
def _median_tiles_sliding(data, offsets, heights, widths, row_start, dys, lo, hi):
    """
    The tiles' sliding median (see _sliding_median_row), in one parallel loop over all their
    rows.
    """
    out = np.full(data.size, np.nan)
    n = 0
    for k in range(dys.size):
        n += hi[k] - lo[k] + 1
    for task in numba.prange(row_start[-1]):
        k = np.searchsorted(row_start, task, side="right") - 1
        h, w, o = heights[k], widths[k], offsets[k]
        win = np.empty(n)
        tmp = np.empty(n)
        add = np.empty(dys.size)
        rem = np.empty(dys.size)
        tile = data[o : o + h * w].reshape((h, w))
        _sliding_median_row(tile, out[o : o + h * w].reshape((h, w)), task - row_start[k], dys, lo, hi,
                            win, tmp, add, rem)
    return out


def _row_spans(kernel):
    """
    The kernel's rows as spans of columns (row offset, first and last column offset from the
    centre), or None if a row's cells aren't contiguous.
    """
    cy, cx = kernel.shape[0] // 2, kernel.shape[1] // 2
    dys, lo, hi = [], [], []
    for row in range(kernel.shape[0]):
        cols = np.nonzero(kernel[row])[0]
        if cols.size == 0:
            continue
        if cols[-1] - cols[0] + 1 != cols.size:
            return None
        dys.append(row - cy)
        lo.append(cols[0] - cx)
        hi.append(cols[-1] - cx)
    return np.array(dys, np.int64), np.array(lo, np.int64), np.array(hi, np.int64)


def _offsets(kernel):
    dy, dx = np.nonzero(kernel)
    return (dy - kernel.shape[0] // 2).astype(np.int64), (dx - kernel.shape[1] // 2).astype(np.int64)


def _check(kernel, smooth_by):
    if smooth_by not in SMOOTH_BY:
        raise ValueError(f"Smooth_by must be 'mean' or 'median', got {smooth_by!r}")
    kernel = np.asarray(kernel, dtype=bool)
    if kernel.ndim != 2 or kernel.shape[0] % 2 == 0 or kernel.shape[1] % 2 == 0:
        raise ValueError("The kernel must be a 2-D array of odd size each way")
    return kernel


def _pack(rasters):
    """
    The rasters one after another in one flat float64 array, with each one's offset, height and
    width, and the index of each one's first row among all the rows.
    """
    tiles = [np.ascontiguousarray(r, dtype=np.float64) for r in rasters]
    heights = np.array([t.shape[0] for t in tiles], dtype=np.int64)
    widths = np.array([t.shape[1] for t in tiles], dtype=np.int64)
    sizes = heights * widths
    offsets = np.concatenate(([0], np.cumsum(sizes)[:-1])).astype(np.int64)
    row_start = np.concatenate(([0], np.cumsum(heights))).astype(np.int64)
    data = tiles[0].ravel() if len(tiles) == 1 else np.concatenate([t.ravel() for t in tiles])
    return data, offsets, heights, widths, row_start


def smooth_rasters(rasters, kernel, smooth_by):
    """
    Several rasters' values (2-D arrays, NaN for no value; e.g. the buffered tiles of a DTM), each
    smoothed by the mean or median of the cells of kernel (a boolean array of odd size each way, see
    circle_kernel) around each cell.

    All the rasters' rows are shared out in one parallel loop, so a batch of tiles keeps more
    threads busy than one tile. Returns a list of float64 arrays, one per raster.
    """
    kernel = _check(kernel, smooth_by)
    if not len(rasters):
        return []
    data, offsets, heights, widths, row_start = _pack(rasters)
    spans = _row_spans(kernel) if smooth_by == "median" else None
    if spans is not None:  # a circle's rows always are spans
        out = _median_tiles_sliding(data, offsets, heights, widths, row_start, *spans)
    else:
        out = _smooth_tiles_full(data, offsets, heights, widths, row_start, *_offsets(kernel),
                                 smooth_by == "median")
    return [out[o : o + h * w].reshape(h, w) for o, h, w in zip(offsets, heights, widths)]


def smooth_raster(values, kernel, smooth_by):
    """
    A raster's values (a 2-D array, NaN for no value; e.g. a DTM) smoothed by the mean or median
    of the cells of kernel (a boolean array of odd size each way, see circle_kernel) around each
    cell.
    """
    return smooth_rasters([values], kernel, smooth_by)[0]


def _smooth(values, dy, dx, median):
    """
    The mean or median of the cells at offsets (dy, dx) around each cell, gathered for every cell
    (no sliding): the reference the sliding median is tested against.
    """
    data, offsets, heights, widths, row_start = _pack([values])
    out = _smooth_tiles_full(data, offsets, heights, widths, row_start, np.asarray(dy, np.int64),
                             np.asarray(dx, np.int64), bool(median))
    return out.reshape(heights[0], widths[0])


def normalized_rasters(rasters, kernel, smooth_by):
    """Each raster minus its smoothed raster (see smooth_rasters)."""
    rasters = [np.asarray(r, dtype=np.float64) for r in rasters]
    return [r - s for r, s in zip(rasters, smooth_rasters(rasters, kernel, smooth_by))]


def normalized_raster(x, kernel, smooth_by):
    """The raster minus the smoothed raster: hummocks positive, hollows negative, a plane 0."""
    return normalized_rasters([x], kernel, smooth_by)[0]
