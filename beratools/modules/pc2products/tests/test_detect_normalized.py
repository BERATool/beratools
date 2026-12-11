"""Whether a LiDAR folder is normalized: every file is checked (normalization_check in the R scripts)."""

import os

import laspy
import numpy as np
import pytest

pytest.importorskip("rpy2")

GROUND = 2


def _write_las(path, x, y, z, classification, zref=None):
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.scales = [0.001, 0.001, 0.001]
    header.offsets = [float(np.min(x)), float(np.min(y)), 0.0]
    if zref is not None:
        header.add_extra_dim(laspy.ExtraBytesParams(name="Zref", type=np.float64))
    las = laspy.LasData(header)
    las.x, las.y, las.z = x, y, z
    las.classification = np.asarray(classification, dtype=np.uint8)
    if zref is not None:
        las.Zref = zref
    las.write(path)


def _tile(path, rng, base_z, n=5000, zref=False):
    """A 100 m tile, every other point ground at base_z, the rest 1-20 m above it."""
    x = 345000 + rng.uniform(0, 100, n)
    y = 6135500 + rng.uniform(0, 100, n)
    is_ground = np.arange(n) % 2 == 0
    z = base_z + np.where(is_ground, rng.normal(0, 0.05, n), rng.uniform(1, 20, n))
    _write_las(path, x, y, z, np.where(is_ground, GROUND, 1), zref=z + 657 if zref else None)


@pytest.fixture(scope="module")
def r_check():
    from beratools.modules.pc2products import r_common

    r_common.initialize_r()
    script = os.path.join(os.path.dirname(r_common.__file__), "r_scripts_collection.r")
    r_common.r["source"](script)
    env = r_common.robjects.globalenv

    def detect(folder):
        return bool(env["detect_normalized"](str(folder))[0])

    def check(folder):
        c = env["normalization_check"](str(folder))
        return {"status": c.rx2("status")[0], "by": list(c.rx2("by"))}

    return detect, check


def test_a_sliver_tile_without_ground_points_is_not_counted(tmp_path, r_check):
    detect, check = r_check
    rng = np.random.default_rng(1)
    # first by name: a few points just past a tile edge, heights, none of them ground
    _write_las(tmp_path / "n_344875_6135500.las", np.array([345000.0] * 4),
               np.array([6135517.0, 6135530.0, 6135560.0, 6135587.0]),
               np.array([5.1, 6.0, 8.2, 9.4]), [1] * 4)
    _tile(tmp_path / "n_345000_6135500.las", rng, 0.0)

    assert detect(tmp_path)
    assert check(tmp_path) == {"status": "yes", "by": ["no ground points", "ground points"]}


def test_elevations_are_settled_by_the_header(tmp_path, r_check):
    detect, check = r_check
    _tile(tmp_path / "a.las", np.random.default_rng(2), 657.0)

    assert not detect(tmp_path)
    assert check(tmp_path) == {"status": "no", "by": ["header"]}


def test_elevations_near_sea_level_are_settled_by_the_ground_points(tmp_path, r_check):
    detect, check = r_check
    _tile(tmp_path / "a.las", np.random.default_rng(3), 12.0)

    assert not detect(tmp_path)
    assert check(tmp_path) == {"status": "no", "by": ["ground points"]}


def test_a_zref_attribute_marks_a_file_normalized(tmp_path, r_check):
    detect, check = r_check
    _tile(tmp_path / "a.las", np.random.default_rng(4), 0.0, zref=True)

    assert detect(tmp_path)
    assert check(tmp_path) == {"status": "yes", "by": ["Zref"]}


def test_a_folder_mixing_normalized_and_raw_files_stops_the_tools(tmp_path, r_check):
    from rpy2.rinterface_lib.embedded import RRuntimeError

    detect, check = r_check
    rng = np.random.default_rng(5)
    _tile(tmp_path / "heights.las", rng, 0.0, zref=True)
    _tile(tmp_path / "raw.las", rng, 657.0)

    assert check(tmp_path)["status"] == "mixed"
    with pytest.raises(RRuntimeError, match="mixes normalized and not normalized files: 1 of 2 .*raw.las"):
        detect(tmp_path)
