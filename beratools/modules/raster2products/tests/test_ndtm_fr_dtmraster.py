"""
Tests for Normalized DTM from DTM Raster (pure Python) and the DTM smoothing it shares with the
hummock/hollow tool (R): the last test, which needs R, checks that the two smooth alike.
"""

from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

import beratools.modules.raster2products.algo_raster_smoothing as smoothing
from beratools.modules.raster2products.ndtm_fr_dtmraster import ndtm_fr_dtmraster, output_name
from beratools.utility.spatial_common import circle_kernel

CELL = 0.25
SIZE = 240  # cells per side, 60 m
HUMMOCK = (20.0, 40.0)  # centre (m from the top-left corner)
HOLLOW = (40.0, 20.0)


def _write_dtm(path, crs="EPSG:3400"):
    """
    A plane tilted 2% to the east, with a hummock 0.5 m high and a hollow 0.5 m deep, each 1 m
    in radius. Smoothing a plane with a symmetric window gives the plane back, so away from the
    edges and the two features the normalized DTM is 0.
    """
    x = (np.arange(SIZE) + 0.5) * CELL
    xx, yy = np.meshgrid(x, x)
    dtm = 500 + 0.02 * xx
    for (cx, cy), height in ((HUMMOCK, 0.5), (HOLLOW, -0.5)):
        dtm += np.where(np.hypot(xx - cx, yy - cy) <= 1.0, height, 0.0)
    profile = dict(driver="GTiff", width=SIZE, height=SIZE, count=1, dtype="float32", crs=crs,
                   transform=from_origin(500000, 6000000 + SIZE * CELL, CELL, CELL), nodata=-9999)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(dtm.astype("float32"), 1)
    return path


def _read(path):
    with rasterio.open(path) as src:
        return src.read(1, masked=True).filled(np.nan), src.transform, src.crs


def _at(values, point):
    col, row = int(point[0] / CELL), int(point[1] / CELL)
    return values[row, col]


def test_ndtm_finds_hummock_and_hollow_and_tiles_match(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    tiled = tmp_path / "tiled"
    whole = tmp_path / "whole"
    # 50-cell tiles: windows cross tile edges everywhere
    ndtm_fr_dtmraster(
        in_dtm=str(dtm), out_folder=str(tiled), Smooth_by="median", Min_ws=4.0, tile_size=50, processes=2
    )
    ndtm_fr_dtmraster(
        in_dtm=str(dtm), out_folder=str(whole), Smooth_by="median", Min_ws=4.0, tile_size=10000, processes=1
    )

    name = "ndtm_dtm_median_4m.tif"
    a, transform, crs = _read(tiled / name)
    b, _, _ = _read(whole / name)
    np.testing.assert_array_equal(a, b)
    with rasterio.open(dtm) as src:
        assert transform == src.transform and crs == src.crs and a.shape == (src.height, src.width)

    # The feature fills a quarter of the window, which shifts the median of the tilted plane by
    # ~1.5 cm, so the heights come out a little under 0.5 m
    assert _at(a, HUMMOCK) == pytest.approx(0.5, abs=0.03)
    assert _at(a, HOLLOW) == pytest.approx(-0.5, abs=0.03)
    inner = a[20:-20, 20:-20]  # away from the DTM's edges
    features = np.abs(inner) > 1e-3
    assert features.sum() < 0.05 * inner.size  # only around the hummock and hollow


def test_ndtm_mean_of_plane_is_zero(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    ndtm_fr_dtmraster(
        in_dtm=str(dtm), out_folder=str(tmp_path), Smooth_by="mean", Min_ws=3.0, tile_size=64, processes=2
    )
    values, _, _ = _read(tmp_path / "ndtm_dtm_mean_3m.tif")
    # a cell far from both features
    assert _at(values, (50.0, 50.0)) == pytest.approx(0.0, abs=1e-4)


def test_ndtm_refuses_dtm_in_degrees(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm_ll.tif", crs="EPSG:4326")
    with pytest.raises(Exception, match="not projected"):
        ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path / "out"), Min_ws=3.0)


def test_ndtm_checks_inputs(tmp_path):
    with pytest.raises(FileNotFoundError):
        ndtm_fr_dtmraster(in_dtm=str(tmp_path / "missing.tif"), out_folder=str(tmp_path))
    dtm = _write_dtm(tmp_path / "dtm.tif")
    with pytest.raises(ValueError, match="Smooth_by"):
        ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path), Smooth_by="max")


def test_ndtm_window_holds_only_real_neighbours_at_the_edge(tmp_path):
    """
    A flat DTM at 0 with its west column at 1. A 0.5 m window on 0.25 m cells is a cross of 5
    cells; on the west column it holds the cell, the two above and below it (1) and the one east
    (0), so the mean is 3/4 and the normalized DTM 1 - 3/4 = 0.25. Copying the edge cells outwards
    would put a fifth 1 in the window and give 0.2.
    """
    dtm = np.zeros((20, 20), dtype="float32")
    dtm[:, 0] = 1
    profile = dict(driver="GTiff", width=20, height=20, count=1, dtype="float32", crs="EPSG:3400",
                   transform=from_origin(500000, 6000005, CELL, CELL), nodata=-9999)
    with rasterio.open(tmp_path / "edge.tif", "w", **profile) as dst:
        dst.write(dtm, 1)
    ndtm_fr_dtmraster(
        in_dtm=str(tmp_path / "edge.tif"), out_folder=str(tmp_path), Min_ws=2 * CELL, processes=1
    )
    values, _, _ = _read(tmp_path / "ndtm_edge_mean_0.5m.tif")
    assert values[10, 0] == pytest.approx(0.25, abs=1e-6)
    assert values[10, 1] == pytest.approx(-1 / 5, abs=1e-6)  # inside: a full cross with one 1


def test_ndtm_smallest_window_is_twice_the_cell_size(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    # 0.5 m on 0.25 m cells: a radius of 1 cell, a window 3 cells across
    ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path), Min_ws=2 * CELL, processes=1)
    assert (tmp_path / "ndtm_dtm_mean_0.5m.tif").exists()
    with pytest.raises(Exception, match="at least 0.5 m"):
        ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path), Min_ws=0.4, processes=1)


def test_ndtm_removes_partial_file_and_writes_float32(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    out = tmp_path / "out"
    out.mkdir()
    partial = out / "ndtm_dtm_mean_3m.partial.tif"
    partial.write_bytes(b"cut short")
    ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(out), Min_ws=3.0, processes=1)
    assert not partial.exists()
    assert sorted(f.name for f in out.glob("ndtm_*m.tif")) == ["ndtm_dtm_mean_3m.tif"]
    with rasterio.open(out / "ndtm_dtm_mean_3m.tif") as src:
        assert src.dtypes[0] == "float32"
        assert src.tags(ns="IMAGE_STRUCTURE").get("PREDICTOR") == "3"


def test_output_name_writes_min_ws_as_r_prints_it():
    assert output_name("a/Merged_TIN_DTM.tif", "mean", 3.0) == "ndtm_Merged_TIN_DTM_mean_3m.tif"
    assert output_name("dtm.vrt", "median", "4.5") == "ndtm_dtm_median_4.5m.tif"


def test_circle_kernel_is_a_true_circle_on_cells_that_are_not_square():
    kernel = circle_kernel(1.5, 0.3, 0.2)
    assert kernel.shape == (15, 11)  # 7 rows and 5 columns each way
    rows, cols = np.nonzero(kernel)
    assert np.hypot((cols - 5) * 0.3, (rows - 7) * 0.2).max() <= 1.5
    assert (
        kernel[0, 5] and kernel[14, 5] and kernel[7, 0] and kernel[7, 10]
    )  # 1.4 m up and down, 1.5 m across
    # the millionth added to the radius keeps the ring at radius / cell size stored rounded
    assert circle_kernel(1.5, 0.25 * (1 + 1e-8), 0.25 * (1 + 1e-8)).shape == (13, 13)


def _smooth_brute_force(dtm, kernel, smooth_by):
    """The mean or median of the real cells of the window, cell by cell."""
    ky, kx = kernel.shape[0] // 2, kernel.shape[1] // 2
    rows, cols = dtm.shape
    out = np.full(dtm.shape, np.nan)
    for r in range(rows):
        for c in range(cols):
            if np.isnan(dtm[r, c]):
                continue
            window = np.full(kernel.shape, np.nan)
            r0, r1, c0, c1 = max(0, r - ky), min(rows, r + ky + 1), max(0, c - kx), min(cols, c + kx + 1)
            window[r0 - r + ky : r1 - r + ky, c0 - c + kx : c1 - c + kx] = dtm[r0:r1, c0:c1]
            values = window[kernel]
            out[r, c] = (np.nanmean if smooth_by == "mean" else np.nanmedian)(values)
    return out


@pytest.mark.parametrize("smooth_by", ["mean", "median"])
def test_smooth_raster_matches_brute_force_with_gaps_and_edges(smooth_by):
    rng = np.random.default_rng(1)
    dtm = rng.normal(500, 1, (40, 30))
    dtm[rng.random(dtm.shape) < 0.1] = np.nan
    dtm[:5, :8] = np.nan
    kernel = circle_kernel(1.0, 0.25, 0.2)
    np.testing.assert_allclose(smoothing.smooth_raster(dtm, kernel, smooth_by),
                               _smooth_brute_force(dtm, kernel, smooth_by), rtol=0, atol=1e-9)


def test_ndtm_threads_give_the_same_values(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path / "one"), Smooth_by="median", processes=1)
    ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path / "four"), Smooth_by="median", processes=4)
    a, b = (
        _read(tmp_path / "one" / "ndtm_dtm_median_3m.tif")[0],
        _read(tmp_path / "four" / "ndtm_dtm_median_3m.tif")[0],
    )
    np.testing.assert_array_equal(a, b)


def test_ndtm_refuses_dtm_with_no_values(tmp_path):
    empty = np.full((20, 20), -9999, dtype="float32")
    profile = dict(driver="GTiff", width=20, height=20, count=1, dtype="float32", crs="EPSG:3400",
                   transform=from_origin(500000, 6000005, CELL, CELL), nodata=-9999)
    with rasterio.open(tmp_path / "empty.tif", "w", **profile) as dst:
        dst.write(empty, 1)
    with pytest.raises(ValueError, match="no values"):
        ndtm_fr_dtmraster(in_dtm=str(tmp_path / "empty.tif"), out_folder=str(tmp_path / "out"))
    assert not list((tmp_path / "out").glob("ndtm_*"))

# ---------------------------------------------------------------------------
# A folder of DTM files
# ---------------------------------------------------------------------------


def _split_dtm(dtm_path, folder, pieces, overlap=0, edit=None):
    """
    Cut the DTM into pieces x pieces files (named in row-major order), each overlapping its
    neighbours by `overlap` cells; edit(name, values) may change a file's values.
    """
    folder.mkdir(exist_ok=True)
    with rasterio.open(dtm_path) as src:
        values, profile = src.read(1), src.profile
    step = SIZE // pieces
    paths = []
    for i in range(pieces):
        for j in range(pieces):
            r0, c0 = max(0, i * step - overlap), max(0, j * step - overlap)
            r1, c1 = min(SIZE, (i + 1) * step + overlap), min(SIZE, (j + 1) * step + overlap)
            part = values[r0:r1, c0:c1].copy()
            name = f"dtm_{i}{j}.tif"
            if edit:
                part = edit(name, part)
            t = profile["transform"]
            p = dict(profile, width=c1 - c0, height=r1 - r0,
                     transform=from_origin(t.c + c0 * CELL, t.f - r0 * CELL, CELL, CELL))
            with rasterio.open(folder / name, "w", **p) as dst:
                dst.write(part, 1)
            paths.append((folder / name, (r0, c0, r1, c1)))
    return paths


def test_folder_outputs_per_file_join_without_seams(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    whole = ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path / "whole"), Smooth_by="median")
    assert [Path(p).name for p in whole] == ["ndtm_dtm_median_3m.tif"]
    expected = _read(tmp_path / "whole" / "ndtm_dtm_median_3m.tif")[0]

    parts = _split_dtm(dtm, tmp_path / "tiles", 3)
    out = tmp_path / "out"
    written = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(out), Smooth_by="median",
                                tile_size=50)
    assert len(written) == 9
    for path, (r0, c0, r1, c1) in parts:
        values, transform, _ = _read(out / f"ndtm_{path.stem}_median_3m.tif")
        with rasterio.open(path) as src:
            assert transform == src.transform and values.shape == (src.height, src.width)
        np.testing.assert_array_equal(values, expected[r0:r1, c0:c1])


def test_folder_merged_output_equals_the_whole_dtm(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(tmp_path / "whole"))
    _split_dtm(dtm, tmp_path / "tiles", 2)
    written = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "out"),
                                merge_output="true")
    # the merged output first, then the one per file
    assert [Path(p).name for p in written] == ["ndtm_tiles_mean_3m.tif"] + [
        f"ndtm_dtm_{i}{j}_mean_3m.tif" for i in range(2) for j in range(2)]
    a, ta, _ = _read(tmp_path / "whole" / "ndtm_dtm_mean_3m.tif")
    b, tb, _ = _read(tmp_path / "out" / "ndtm_tiles_mean_3m.tif")
    assert ta == tb
    np.testing.assert_array_equal(a, b)


def test_folder_merged_also_writes_the_per_file_outputs(tmp_path, capsys):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    # overlapping files, and 37-cell tiles that straddle the files' edges
    parts = _split_dtm(dtm, tmp_path / "tiles", 3, overlap=4,
                       edit=lambda name, v: v + 1 if name == "dtm_11.tif" else v)
    per_file = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "per_file"),
                                 Smooth_by="median", tile_size=37)
    capsys.readouterr()
    both = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "both"),
                             Smooth_by="median", tile_size=37, merge_output=True)
    assert [Path(p).name for p in both] == ["ndtm_tiles_median_3m.tif"] + [Path(p).name for p in per_file]
    # one tiling of the mosaic: each tile smoothed once, for all the outputs
    n = (-(-SIZE // 37)) ** 2
    assert f"Normalized DTM tiles {n} of {n}\"" in capsys.readouterr().out
    merged = _read(tmp_path / "both" / "ndtm_tiles_median_3m.tif")[0]
    for path, (r0, c0, r1, c1) in parts:
        name = f"ndtm_{path.stem}_median_3m.tif"
        a, ta, _ = _read(tmp_path / "per_file" / name)
        b, tb, _ = _read(tmp_path / "both" / name)
        assert ta == tb
        np.testing.assert_array_equal(a, b)
        np.testing.assert_array_equal(b, merged[r0:r1, c0:c1])


def test_folder_merged_output_name_taken_by_a_dtm_file(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 2)
    (tmp_path / "tiles" / "tiles.tif").write_bytes((tmp_path / "tiles" / "dtm_00.tif").read_bytes())
    with pytest.raises(ValueError, match="merged output's name"):
        ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "out"), merge_output=True)


def test_folder_overlap_first_file_wins_and_warns(tmp_path, capsys):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    # the second file (dtm_01) is raised 1 m: where it overlaps dtm_00, dtm_00's values are used
    _split_dtm(dtm, tmp_path / "tiles", 2, overlap=10,
               edit=lambda name, v: v + 1 if name == "dtm_01.tif" else v)
    ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "out"), merge_output=True)
    out = capsys.readouterr().out
    assert "Warning! 6 pair(s) of DTM files overlap" in out and "first file in name order wins" in out

    # inside dtm_00, away from the band where dtm_01's raised values start, the ndtm is the plane's 0
    merged = _read(tmp_path / "out" / "ndtm_tiles_mean_3m.tif")[0]
    assert merged[60, 100] == pytest.approx(0.0, abs=1e-4)
    # in the overlap (cols 110-129) dtm_00 wins: a window 6 cells wide each way still sees only it
    assert merged[60, 120] == pytest.approx(0.0, abs=1e-4)
    # just past the overlap, dtm_01's raised values meet dtm_00's: a step the smoothing sees
    assert merged[60, 131] > 0.1


def test_folder_skips_ndtm_merged_and_partial_files(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 2)
    # the outputs written into the DTM folder itself aren't read as DTMs on the next run
    first = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "tiles"))
    (tmp_path / "tiles" / "x.partial.tif").write_bytes(b"cut short")
    # nor is a Merged_* mosaic next to the tiles, as Generate DTM from LiDAR Data writes
    (tmp_path / "tiles" / "Merged_TIN_DTM.tif").write_bytes(dtm.read_bytes())
    again = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "tiles"))
    assert len(first) == len(again) == 4


def test_folder_refuses_files_off_the_grid(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    parts = _split_dtm(dtm, tmp_path / "tiles", 2)
    path = parts[1][0]
    with rasterio.open(path) as src:
        values, profile = src.read(1), src.profile
    t = profile["transform"]
    profile["transform"] = from_origin(t.c + CELL / 3, t.f, CELL, CELL)  # a third of a cell off
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(values, 1)
    with pytest.raises(ValueError, match="not on the grid"):
        ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "out"))


def test_folder_refuses_other_cell_size_or_crs(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    folder = tmp_path / "tiles"
    _split_dtm(dtm, folder, 2)
    with rasterio.open(folder / "dtm_00.tif") as src:
        values, profile = src.read(1), src.profile
    t = profile["transform"]
    coarse = dict(profile, transform=from_origin(t.c, t.f, 0.5, 0.5))
    with rasterio.open(folder / "dtm_99.tif", "w", **coarse) as dst:
        dst.write(values, 1)
    with pytest.raises(ValueError, match="cell size"):
        ndtm_fr_dtmraster(in_dtm=str(folder), out_folder=str(tmp_path / "out"))
    with rasterio.open(folder / "dtm_99.tif", "w", **dict(profile, crs="EPSG:3401")) as dst:
        dst.write(values, 1)
    with pytest.raises(ValueError, match="CRS"):
        ndtm_fr_dtmraster(in_dtm=str(folder), out_folder=str(tmp_path / "out"))


def test_folder_without_dtm_files_is_refused(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(FileNotFoundError, match="No DTM GeoTIFFs"):
        ndtm_fr_dtmraster(in_dtm=str(tmp_path / "empty"), out_folder=str(tmp_path / "out"))


@pytest.mark.parametrize("radius, res_x, res_y", [(1.5, 0.1, 0.1), (1.0, 0.25, 0.2), (0.25, 0.25, 0.25)])
def test_sliding_median_is_identical_to_the_full_median(radius, res_x, res_y):
    """
    The median slides along each row (keeping the window sorted); it gives exactly the values of
    finding the median of the whole window at every cell, with ties, gaps and edges.
    """
    rng = np.random.default_rng(3)
    values = np.round(500 + rng.normal(0, 1, (120, 97)).cumsum(0) * 0.01, 2)  # many ties
    values[rng.random(values.shape) < 0.1] = np.nan
    values[:20, :30] = np.nan
    kernel = circle_kernel(radius, res_x, res_y)
    dy, dx = np.nonzero(kernel)
    full = smoothing._smooth(values, (dy - kernel.shape[0] // 2).astype(np.int64),
                             (dx - kernel.shape[1] // 2).astype(np.int64), True)
    np.testing.assert_array_equal(smoothing.smooth_raster(values, kernel, "median"), full)


def test_median_of_a_kernel_with_gaps_in_its_rows():
    """A ring (its middle row isn't one span of columns) can't slide; it uses the full median."""
    ring = np.ones((5, 5), dtype=bool)
    ring[1:4, 1:4] = False
    assert smoothing._row_spans(ring) is None
    values = np.random.default_rng(4).normal(0, 1, (30, 30))
    np.testing.assert_allclose(smoothing.smooth_raster(values, ring, "median"),
                               _smooth_brute_force(values, ring, "median"), rtol=0, atol=1e-12)


def test_folder_headers_read_one_at_a_time_or_on_threads_alike(tmp_path, monkeypatch, capsys):
    from beratools.modules.raster2products import ndtm_fr_dtmraster as tool

    dtm = _write_dtm(tmp_path / "dtm.tif")
    files = [p for p, _ in _split_dtm(dtm, tmp_path / "tiles", 4)]  # 16 files: 1 + 8 probed, 7 more
    mosaic = tool.Mosaic(files)
    serial = mosaic._read_headers(threads=False)
    threaded = mosaic._read_headers(threads=True)
    assert serial == threaded and len(serial) == 16

    # quick opens (a local disk) stay one at a time; slow ones switch to threads
    capsys.readouterr()
    tool.Mosaic(files)
    assert "slow to open" not in capsys.readouterr().out
    monkeypatch.setattr(tool, "HEADER_SLOW_OPEN", 0.0)
    slow = tool.Mosaic(files)
    assert "slow to open" in capsys.readouterr().out
    np.testing.assert_array_equal(slow.rects, mosaic.rects)


def test_sidecar_files_are_looked_for_only_when_they_matter(tmp_path, capsys):
    from beratools.modules.raster2products import ndtm_fr_dtmraster as tool

    dtm = _write_dtm(tmp_path / "dtm.tif")
    assert not tool.sidecars_matter(dtm)

    # a DTM whose no-data value is only in its .aux.xml: GDAL must look for it
    values = _read(dtm)[0].astype("float32")
    values[:10, :] = -1
    profile = dict(driver="GTiff", width=SIZE, height=SIZE, count=1, dtype="float32", crs="EPSG:3400",
                   transform=from_origin(500000, 6000000 + SIZE * CELL, CELL, CELL))
    with rasterio.open(tmp_path / "aux.tif", "w", **profile) as dst:
        dst.write(values, 1)
    (tmp_path / "aux.tif.aux.xml").write_text(
        '<PAMDataset><PAMRasterBand band="1"><NoDataValue>-1</NoDataValue></PAMRasterBand></PAMDataset>')
    assert tool.sidecars_matter(tmp_path / "aux.tif")
    ndtm_fr_dtmraster(in_dtm=str(tmp_path / "aux.tif"), out_folder=str(tmp_path / "out"))
    assert "reads differently without its sidecar files" in capsys.readouterr().out
    out = _read(tmp_path / "out" / "ndtm_aux_mean_3m.tif")[0]
    assert np.isnan(out[:10]).all() and not np.isnan(out[10:]).any()  # -1 read as no data


def test_folder_gives_the_same_values_with_few_files_kept_open(tmp_path, monkeypatch):
    from beratools.modules.raster2products import ndtm_fr_dtmraster as tool

    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 3)
    ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "many"), merge_output=True,
                      tile_size=50)
    monkeypatch.setattr(tool, "OPEN_FILES", 2)
    ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "few"), merge_output=True,
                      tile_size=50)
    np.testing.assert_array_equal(_read(tmp_path / "many" / "ndtm_tiles_mean_3m.tif")[0],
                                  _read(tmp_path / "few" / "ndtm_tiles_mean_3m.tif")[0])


def test_smoothing_tiles_together_equals_one_by_one():
    rng = np.random.default_rng(5)
    tiles = [rng.normal(500, 1, shape) for shape in ((40, 33), (7, 90), (61, 12), (1, 5))]
    tiles[0][rng.random(tiles[0].shape) < 0.2] = np.nan
    kernel = circle_kernel(1.0, 0.25, 0.2)
    for smooth_by in ("mean", "median"):
        together = smoothing.smooth_rasters(tiles, kernel, smooth_by)
        for tile, out in zip(tiles, together):
            np.testing.assert_array_equal(out, smoothing.smooth_raster(tile, kernel, smooth_by))


@pytest.mark.parametrize("rows_per_thread, memory_fraction", [(10**6, 0.25), (0, 0.25), (10**6, 1e-12)])
def test_batches_give_the_same_values(tmp_path, monkeypatch, rows_per_thread, memory_fraction):
    """All tiles in one batch, one tile per batch, or a memory cap of one tile: the same outputs."""
    from beratools.modules.raster2products import ndtm_fr_dtmraster as tool

    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 3)
    ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "ref"), Smooth_by="median",
                      tile_size=50)
    monkeypatch.setattr(tool, "BATCH_ROWS_PER_THREAD", rows_per_thread)
    monkeypatch.setattr(tool, "BATCH_MEMORY_FRACTION", memory_fraction)
    ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "out"), Smooth_by="median",
                      tile_size=50)
    for ref in sorted((tmp_path / "ref").glob("ndtm_*.tif")):
        np.testing.assert_array_equal(_read(ref)[0], _read(tmp_path / "out" / ref.name)[0])


def test_a_read_error_stops_the_run_and_leaves_no_partial_files(tmp_path, monkeypatch):
    from beratools.modules.raster2products import ndtm_fr_dtmraster as tool

    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 3)
    reads = [0]
    read = tool.Mosaic.read

    def failing_read(self, *args):
        reads[0] += 1
        if reads[0] == 5:
            raise OSError("the drive went away")
        return read(self, *args)

    monkeypatch.setattr(tool.Mosaic, "read", failing_read)
    with pytest.raises(OSError, match="the drive went away"):
        ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "out"), tile_size=50)
    assert not list((tmp_path / "out").glob("*.partial.tif"))


def test_a_write_error_stops_the_run_and_leaves_no_partial_files(tmp_path, monkeypatch):
    import rasterio.io

    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 3)
    writes = [0]
    write = rasterio.io.DatasetWriter.write

    def failing_write(self, *args, **kwargs):
        writes[0] += 1
        if writes[0] == 4:
            raise OSError("the disk is full")
        return write(self, *args, **kwargs)

    monkeypatch.setattr(rasterio.io.DatasetWriter, "write", failing_write)
    with pytest.raises(OSError, match="the disk is full"):
        ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(tmp_path / "out"), tile_size=50)
    assert not list((tmp_path / "out").glob("*.partial.tif"))


def _stamps(folder):
    """{file name: modification time} of the outputs in folder."""
    return {p.name: p.stat().st_mtime_ns for p in Path(folder).glob("ndtm_*.tif")}


def test_skip_existing_keeps_complete_outputs_and_makes_the_rest(tmp_path, capsys):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 2)
    out = tmp_path / "out"
    first = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(out), tile_size=50)
    expected = {Path(p).name: _read(p)[0] for p in first}
    # a run that stopped: one output missing, one cut short some other way (not a .partial file)
    (out / "ndtm_dtm_00_mean_3m.tif").unlink()
    (out / "ndtm_dtm_01_mean_3m.tif").write_bytes(b"II*\x00 cut short")
    before = _stamps(out)
    capsys.readouterr()

    again = ndtm_fr_dtmraster(in_dtm=str(tmp_path / "tiles"), out_folder=str(out), tile_size=50,
                              skip_existing="true")

    assert again == first
    text = capsys.readouterr().out
    assert "Checking which outputs of an earlier run are complete..." in text
    assert "Skipping 2 normalized DTM(s) complete from an earlier run" in text
    after = _stamps(out)
    for name in ("ndtm_dtm_10_mean_3m.tif", "ndtm_dtm_11_mean_3m.tif"):
        assert after[name] == before[name]  # kept, not written again
    assert after["ndtm_dtm_01_mean_3m.tif"] != before["ndtm_dtm_01_mean_3m.tif"]
    for name, values in expected.items():
        np.testing.assert_array_equal(_read(out / name)[0], values)


def test_skip_existing_with_the_merged_output(tmp_path, capsys):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    _split_dtm(dtm, tmp_path / "tiles", 2)
    out = tmp_path / "out"
    run = dict(in_dtm=str(tmp_path / "tiles"), out_folder=str(out), tile_size=50, merge_output=True)
    first = ndtm_fr_dtmraster(**run)
    expected = {Path(p).name: _read(p)[0] for p in first}

    # the merged output complete: only the missing per-file output is made, tiled on its own
    (out / "ndtm_dtm_11_mean_3m.tif").unlink()
    capsys.readouterr()
    assert ndtm_fr_dtmraster(**run, skip_existing=True) == first
    n = (-(-(SIZE // 2) // 50)) ** 2
    assert f"Normalized DTM tiles {n} of {n}\"" in capsys.readouterr().out

    # the merged output missing: it is made again, with the per-file output missing, in one tiling
    (out / "ndtm_tiles_mean_3m.tif").unlink()
    (out / "ndtm_dtm_00_mean_3m.tif").unlink()
    before = _stamps(out)
    capsys.readouterr()
    assert ndtm_fr_dtmraster(**run, skip_existing=True) == first
    n = (-(-SIZE // 50)) ** 2
    assert f"Normalized DTM tiles {n} of {n}\"" in capsys.readouterr().out
    after = _stamps(out)
    assert after["ndtm_dtm_01_mean_3m.tif"] == before["ndtm_dtm_01_mean_3m.tif"]
    for name, values in expected.items():
        np.testing.assert_array_equal(_read(out / name)[0], values)

    # all complete: nothing is smoothed
    capsys.readouterr()
    assert ndtm_fr_dtmraster(**run, skip_existing=True) == first
    text = capsys.readouterr().out
    assert "nothing to do" in text and "Normalized DTM tiles" not in text


def test_without_skip_existing_the_outputs_are_written_again(tmp_path):
    dtm = _write_dtm(tmp_path / "dtm.tif")
    out = tmp_path / "out"
    ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(out))
    before = _stamps(out)
    ndtm_fr_dtmraster(in_dtm=str(dtm), out_folder=str(out))
    assert _stamps(out)["ndtm_dtm_mean_3m.tif"] != before["ndtm_dtm_mean_3m.tif"]
