"""
Tests for CHM from DSM and DTM Rasters: the DTM resampled onto the DSM's grid whatever its cells,
grid, CRS or tiling, and the checks of its coverage and vertical datum.

The ground is a tilted plane, which bilinear resampling and averaging give back exactly, so the CHM
must equal the canopy heights put on the plane, whatever grid the DTM has.
"""

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin

from beratools.modules.raster2products.chm_fr_dsm_dtm import chm_fr_dsm_dtm, raster_files

CRS = "EPSG:3400"  # NAD83 / Alberta 10-TM (Forest), metres
LEFT, TOP = 500000.0, 6000060.0
SIZE_M = 60.0
DSM_CELL = 0.25


def _ground(x, y):
    return 500 + 0.02 * (x - LEFT) + 0.01 * (TOP - y)


def _canopy(x, y):
    """15 m trees over most of the area, with a clearing (0 m) in the south-west quarter."""
    clearing = (x - LEFT < SIZE_M / 2) & (TOP - y > SIZE_M / 2)
    return np.where(clearing, 0.0, 15.0)


def _centres(left, top, cell, width, height):
    xs = left + (np.arange(width) + 0.5) * cell
    ys = top - (np.arange(height) + 0.5) * cell
    return np.meshgrid(xs, ys)


def _write(path, values, left, top, cell, crs=CRS):
    profile = dict(driver="GTiff", width=values.shape[1], height=values.shape[0], count=1, dtype="float32",
                   crs=crs, transform=from_origin(left, top, cell, cell), nodata=-9999)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(values.astype("float32"), 1)
    return path


def _write_dsm(path, left=LEFT, top=TOP, width_m=SIZE_M, height_m=SIZE_M, scale=1.0):
    n_x, n_y = int(round(width_m / DSM_CELL)), int(round(height_m / DSM_CELL))
    xx, yy = _centres(left, top, DSM_CELL, n_x, n_y)
    return _write(path, (_ground(xx, yy) + _canopy(xx, yy)) * scale, left, top, DSM_CELL)


def _write_dtm(path, cell, left=LEFT - 2, top=TOP + 2, width_m=SIZE_M + 4, height_m=SIZE_M + 4, offset=0.0):
    """A DTM a little larger than the DSM, so the DSM's edge cells have DTM neighbours too."""
    n_x, n_y = int(round(width_m / cell)), int(round(height_m / cell))
    xx, yy = _centres(left, top, cell, n_x, n_y)
    return _write(path, _ground(xx, yy) + offset, left, top, cell)


def _read(path):
    with rasterio.open(path) as src:
        return src.read(1, masked=True).filled(np.nan), src.transform, src.crs


def _expected(transform, shape):
    xx, yy = _centres(transform.c, transform.f, transform.a, shape[1], shape[0])
    return _canopy(xx, yy)


def test_same_grid_gives_the_canopy(tmp_path):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    dtm = _write_dtm(tmp_path / "dtm.tif", DSM_CELL)
    out = chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "out"))

    assert out == [(tmp_path / "out" / "chm_dsm.tif").as_posix()]
    chm, transform, crs = _read(out[0])
    with rasterio.open(dsm) as src:
        assert transform == src.transform and crs == src.crs and chm.shape == (src.height, src.width)
    np.testing.assert_allclose(chm, _expected(transform, chm.shape), atol=1e-3)


@pytest.mark.parametrize("cell, method", [(1.0, "bilinear"), (0.1, "average")])
def test_dtm_on_another_grid_is_resampled(tmp_path, capsys, cell, method):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    # cells of another size, on a grid shifted by part of a cell
    dtm = _write_dtm(tmp_path / "dtm.tif", cell, left=LEFT - 2.3, top=TOP + 2.7)
    out = chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "out"), tile_size=64)

    assert f"DTM resampled by {method}" in capsys.readouterr().out
    chm, transform, _ = _read(out[0])
    expected = _expected(transform, chm.shape)
    assert not np.isnan(chm).any()
    # the canopy's edge is a step the DSM has in its own cells, so the plane comes back exactly
    np.testing.assert_allclose(chm, expected, atol=1e-3)


def test_windows_join_like_the_whole_raster(tmp_path):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    dtm = _write_dtm(tmp_path / "dtm.tif", 1.0, left=LEFT - 2.3, top=TOP + 2.7)
    a = chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "a"), tile_size=37)
    b = chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "b"), tile_size=10000)
    np.testing.assert_allclose(_read(a[0])[0], _read(b[0])[0], atol=1e-4)


def test_dtm_in_another_crs_is_reprojected(tmp_path):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    # the same ground in UTM 12N, on 0.5 m cells around the DSM
    to_utm = Transformer.from_crs(CRS, "EPSG:26912", always_xy=True)
    to_3400 = Transformer.from_crs("EPSG:26912", CRS, always_xy=True)
    xs, ys = to_utm.transform([LEFT - 5, LEFT + SIZE_M + 5], [TOP + 5, TOP - SIZE_M - 5])
    left, top = min(xs) - 5, max(ys) + 5
    n = int((max(xs) - min(xs) + 10) / 0.5)
    xx, yy = _centres(left, top, 0.5, n, n)
    gx, gy = to_3400.transform(xx, yy)
    dtm = _write(tmp_path / "dtm_utm.tif", _ground(gx, gy), left, top, 0.5, crs="EPSG:26912")

    out = chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "out"))
    chm, transform, crs = _read(out[0])
    assert crs == rasterio.crs.CRS.from_string(CRS)
    np.testing.assert_allclose(chm, _expected(transform, chm.shape), atol=0.01)


def test_folders_tiled_differently(tmp_path):
    dsm_dir, dtm_dir = tmp_path / "dsm", tmp_path / "dtm"
    dsm_dir.mkdir()
    dtm_dir.mkdir()
    # DSM in 2 x 2 tiles of 30 m, as Generate CHM and DSM from LiDAR Data names them, next to its CHM
    # tiles and merged DSM, which aren't read
    for i in range(2):
        for j in range(2):
            name = f"t{i}{j}_TIN"
            _write_dsm(dsm_dir / f"{name}_DSM.tif", LEFT + 30 * i, TOP - 30 * j, 30, 30)
            _write(dsm_dir / f"{name}_CHM.tif", np.zeros((4, 4)), LEFT, TOP, 1.0)
    _write_dsm(dsm_dir / "Merged_TIN_DSM.tif")
    # DTM in three 22 m strips of 0.5 m cells on one grid
    for k in range(3):
        _write_dtm(dtm_dir / f"strip{k}.tif", 0.5, top=TOP + 2 - 22 * k, height_m=22)

    out = chm_fr_dsm_dtm(in_dsm=str(dsm_dir), in_dtm=str(dtm_dir), out_folder=str(tmp_path / "out"))

    expected_names = [f"chm_t{i}{j}_TIN_DSM.tif" for i in range(2) for j in range(2)]
    assert sorted(p.rsplit("/", 1)[1] for p in out) == expected_names
    for path in out:
        chm, transform, _ = _read(path)
        assert chm.shape == (120, 120)
        np.testing.assert_allclose(chm, _expected(transform, chm.shape), atol=1e-3)


def test_folder_reads_only_tagged_files(tmp_path):
    folder = tmp_path / "rasters"
    folder.mkdir()
    for name in ("a_DSM.tif", "a_CHM.tif", "Merged_TIN_DSM.tif", "chm_old.tif", "b_DSM.partial.tif"):
        _write(folder / name, np.zeros((2, 2)), LEFT, TOP, 1.0)
    assert [f.name for f in raster_files(folder, "DSM")] == ["a_DSM.tif"]


def test_partial_coverage_is_warned_and_left_without_values(tmp_path, capsys):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    dtm = _write_dtm(tmp_path / "dtm.tif", 0.5, width_m=32)  # under the DSM's western half only
    out = chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "out"))

    assert "The DTM lies under only" in capsys.readouterr().out
    chm, transform, _ = _read(out[0])
    assert np.isnan(chm[:, -20:]).all()
    np.testing.assert_allclose(chm[:, :100], _expected(transform, chm.shape)[:, :100], atol=1e-3)


def test_dsm_tile_outside_the_dtm_is_skipped(tmp_path, capsys):
    dsm_dir = tmp_path / "dsm"
    dsm_dir.mkdir()
    _write_dsm(dsm_dir / "near.tif")
    _write_dsm(dsm_dir / "far.tif", left=LEFT + 1000)
    dtm = _write_dtm(tmp_path / "dtm.tif", 1.0)
    out = chm_fr_dsm_dtm(in_dsm=str(dsm_dir), in_dtm=str(dtm), out_folder=str(tmp_path / "out"))

    assert [p.rsplit("/", 1)[1] for p in out] == ["chm_near.tif"]
    assert "No CHM for 1 DSM file(s) the DTM isn't under (far.tif)" in capsys.readouterr().out

    with pytest.raises(ValueError, match="lies under none"):
        chm_fr_dsm_dtm(in_dsm=str(dsm_dir / "far.tif"), in_dtm=str(dtm), out_folder=str(tmp_path / "out2"))


@pytest.mark.parametrize("swap", [False, True])
def test_dtm_above_the_dsm_is_refused(tmp_path, swap):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    if swap:  # the DSM given as the DTM, and the DTM as the DSM
        dtm = _write_dtm(tmp_path / "dtm.tif", DSM_CELL, left=LEFT, top=TOP, width_m=SIZE_M, height_m=SIZE_M)
        dsm, dtm = dtm, dsm
    else:  # a DTM 30 m higher, as from another vertical datum
        dtm = _write_dtm(tmp_path / "dtm.tif", 1.0, offset=30.0)
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="same vertical datum"):
        chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(out))
    assert list(out.iterdir()) == []  # no CHM, not even a partly written one


def test_dsm_in_feet_is_warned(tmp_path, capsys):
    dsm = _write_dsm(tmp_path / "dsm.tif", scale=3.28084)
    dtm = _write_dtm(tmp_path / "dtm.tif", 1.0)
    chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "out"))
    assert "taller than nearly any canopy" in capsys.readouterr().out


def test_small_negative_heights_become_zero(tmp_path, capsys):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    dtm = _write_dtm(tmp_path / "dtm.tif", DSM_CELL, offset=0.3)  # 0.3 m above the clearing's ground
    out = chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "out"))

    assert "Warning!" not in capsys.readouterr().out
    chm, transform, _ = _read(out[0])
    expected = np.maximum(_expected(transform, chm.shape) - 0.3, 0)
    np.testing.assert_allclose(chm, expected, atol=1e-3)


def test_inputs_need_a_crs(tmp_path):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    xx, yy = _centres(LEFT, TOP, 1.0, 60, 60)
    dtm = _write(tmp_path / "dtm.tif", _ground(xx, yy), LEFT, TOP, 1.0, crs=None)
    with pytest.raises(ValueError, match="DTM has no CRS"):
        chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dtm), out_folder=str(tmp_path / "out"))


def test_same_file_as_dsm_and_dtm_is_refused(tmp_path):
    dsm = _write_dsm(tmp_path / "dsm.tif")
    with pytest.raises(ValueError, match="same file"):
        chm_fr_dsm_dtm(in_dsm=str(dsm), in_dtm=str(dsm), out_folder=str(tmp_path / "out"))


def test_skip_existing_keeps_complete_chms_and_makes_the_rest(tmp_path, capsys):
    dsm_dir = tmp_path / "dsm"
    dsm_dir.mkdir()
    for i in range(2):
        for j in range(2):
            _write_dsm(dsm_dir / f"t{i}{j}.tif", LEFT + 30 * i, TOP - 30 * j, 30, 30)
    dtm = _write_dtm(tmp_path / "dtm.tif", 0.5)
    out = tmp_path / "out"
    first = chm_fr_dsm_dtm(in_dsm=str(dsm_dir), in_dtm=str(dtm), out_folder=str(out))
    # a run that stopped: one CHM missing, one cut short some other way (not a .partial file)
    (out / "chm_t00.tif").unlink()
    (out / "chm_t01.tif").write_bytes(b"II*\x00 cut short")
    before = {p.name: p.stat().st_mtime_ns for p in out.glob("chm_*.tif")}
    capsys.readouterr()

    again = chm_fr_dsm_dtm(in_dsm=str(dsm_dir), in_dtm=str(dtm), out_folder=str(out), skip_existing="true")

    assert again == first
    text = capsys.readouterr().out
    assert "Skipping 2 CHM(s) complete from an earlier run" in text
    assert text.count("CHM saved to:") == 2
    after = {p.name: p.stat().st_mtime_ns for p in out.glob("chm_*.tif")}
    assert after["chm_t10.tif"] == before["chm_t10.tif"] and after["chm_t11.tif"] == before["chm_t11.tif"]
    for path in again:
        chm, transform, _ = _read(path)
        np.testing.assert_allclose(chm, _expected(transform, chm.shape), atol=1e-3)
