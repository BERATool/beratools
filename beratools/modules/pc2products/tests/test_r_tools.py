"""Integration tests: run each PC2Products LiDAR tool on the sample tiles and check its output."""

import shutil
from pprint import pprint

import pytest
from pc2_test_utils import has_lidar_output, has_raster_output, list_files_in_folder

from beratools.modules.pc2products.rpy_CHM_DSM_by import rpy_chm_dsm_by
from beratools.modules.pc2products.rpy_dtm_by import rpy_dtm
from beratools.modules.pc2products.rpy_find_cellsize import rpy_find_cellsize
from beratools.modules.pc2products.rpy_gnd_csf import rpy_gnd_csf
from beratools.modules.pc2products.rpy_las_info import rpy_las_info
from beratools.modules.pc2products.rpy_lidar_index import rpy_lidar_index
from beratools.modules.pc2products.rpy_normalized_PC import rpy_normalized_PC
from beratools.modules.pc2products.rpy_PC2hummock_hollow import rpy_hh2raster
from beratools.utility.spatial_common import decode_file_layer


# Integration TESTS
def test_rpy_dtm(tool_r_arguments_integration):
    """Test for DTM from the LiDAR data tool."""
    args_rpy_dtm = tool_r_arguments_integration["args_rpy_dtm"]
    pprint(args_rpy_dtm)

    rpy_dtm(**args_rpy_dtm)

    out_file_list = list_files_in_folder(args_rpy_dtm["out_folder"])#,"*_TIN_DTM.tif")
    assert has_raster_output(out_file_list,"Merged_*_DTM.tif"), "out_folder no output!"



def test_rpy_dsm(tool_r_arguments_integration):
    """Test for CHM/DSM from the LiDAR tool."""
    args_rpy_dsm = tool_r_arguments_integration["args_dsm_by"]
    pprint(args_rpy_dsm)

    rpy_chm_dsm_by(**args_rpy_dsm)

    out_file_list = list_files_in_folder(args_rpy_dsm["out_folder"])
    assert has_raster_output(out_file_list,"Merged_*_DSM.tif"), "out_folder no output!"


def test_rpy_las_info(tool_r_arguments_integration):
    """Test for LiDAR metadata from the LiDAR tool."""
    args_rpy_las_info = tool_r_arguments_integration["args_las_info"]
    pprint(args_rpy_las_info)

    rpy_las_info(**args_rpy_las_info)

def test_rpy_find_cellsize(tool_r_arguments_integration):
    """"Test for finding cell size from LiDAR data in the LiDAR tool."""
    args_rpy_find_cellsize = tool_r_arguments_integration["args_find_cellsize"]
    pprint(args_rpy_find_cellsize)

    rpy_find_cellsize(**args_rpy_find_cellsize)


def test_rpy_lidar_index(testdata_dir, tmp_path):
    """Test for building the .lax spatial indexes, on a copy of the sample tiles."""
    for f in testdata_dir.joinpath("LiDAR").glob("*.las"):
        shutil.copy(f, tmp_path)
    las_files = sorted(tmp_path.glob("*.las"))
    assert las_files and not list(tmp_path.glob("*.lax"))

    rpy_lidar_index(in_las_folder=tmp_path.as_posix())

    lax_files = [f.with_suffix(".lax") for f in las_files]
    assert all(f.exists() and f.stat().st_size > 0 for f in lax_files)
    built = {f: f.stat().st_mtime_ns for f in lax_files}

    # existing indexes are kept, unless overwrite rebuilds them
    rpy_lidar_index(in_las_folder=tmp_path.as_posix())
    assert {f: f.stat().st_mtime_ns for f in lax_files} == built
    rpy_lidar_index(in_las_folder=tmp_path.as_posix(), overwrite=True)
    assert all(f.exists() and f.stat().st_mtime_ns > built[f] for f in lax_files)


def _las_point_count(path):
    """Points in a LAS file, from its header: the 64-bit count of LAS 1.4, else the legacy one."""
    import struct
    with open(path, "rb") as f:
        header = f.read(255)
    legacy = struct.unpack_from("<I", header, 107)[0]
    if header[25] >= 4 and len(header) >= 255:
        return struct.unpack_from("<Q", header, 247)[0] or legacy
    return legacy


def test_rpy_lidar_tile(testdata_dir, tmp_path):
    """
    Test for tiling the sample tiles by density: every point is kept, the tiles are indexed, and a
    rerun with skip_existing writes nothing again.
    """
    from beratools.modules.pc2products.rpy_lidar_tile import rpy_lidar_tile

    in_folder = testdata_dir.joinpath("LiDAR")
    out_folder = tmp_path / "tiles"
    rpy_lidar_tile(in_las_folder=in_folder.as_posix(), out_folder=out_folder.as_posix(), laz=False)

    tiles = sorted(out_folder.glob("*.las"))
    assert tiles and (out_folder / "tiles.csv").exists()
    assert all(t.with_suffix(".lax").exists() for t in tiles)
    assert sum(_las_point_count(t) for t in tiles) == sum(
        _las_point_count(f) for f in in_folder.glob("*.las")
    )

    written = {t: t.stat().st_mtime_ns for t in tiles}
    rpy_lidar_tile(in_las_folder=in_folder.as_posix(), out_folder=out_folder.as_posix(), laz=False,
                   skip_existing=True)
    assert {t: t.stat().st_mtime_ns for t in sorted(out_folder.glob("*.las"))} == written


def test_rpy_PC2hummock_hollow(tool_r_arguments_integration):
    """"Test for finding cell size from LiDAR data in the LiDAR tool."""
    args_rpy_hh2raster = tool_r_arguments_integration["args_hh"]
    pprint(args_rpy_hh2raster)

    rpy_hh2raster(**args_rpy_hh2raster)
    out_file_list = list_files_in_folder(args_rpy_hh2raster["out_folder"])

    assert (has_raster_output(out_file_list,"Merged_CHH*.tif" )
            and has_raster_output(out_file_list,"Merged_HH*.tif")), "out_folder no output!"

def test_classified_lidar(tool_r_arguments_integration):
    """Test for LiDAR classification output."""
    args_rpy_gnd_csf = tool_r_arguments_integration["args_classify_gnd_csf"]
    pprint(args_rpy_gnd_csf)

    rpy_gnd_csf(**args_rpy_gnd_csf)

    out_file, _ = decode_file_layer(args_rpy_gnd_csf["out_folder"])

    assert has_lidar_output(out_file, ), "out_folder no output!"

def test_normalized_PC(tool_r_arguments_integration):
    """Test for normalized LiDAR output."""
    args_rpy_normalized_PC = tool_r_arguments_integration["args_normalized_PC"]
    pprint(args_rpy_normalized_PC)

    rpy_normalized_PC(**args_rpy_normalized_PC)

    out_file, _ = decode_file_layer(args_rpy_normalized_PC["out_folder"])

    assert has_lidar_output(out_file, ), "out_folder no output!"


# Runs after test_normalized_PC: it reads the normalized tiles that test writes.
def test_rpy_chm(tool_r_arguments_integration):
    """Test for CHM/DSM from the LiDAR tool."""
    args_rpy_chm = tool_r_arguments_integration["args_chm_by"]
    pprint(args_rpy_chm)

    rpy_chm_dsm_by(**args_rpy_chm)

    out_file_list = list_files_in_folder(args_rpy_chm["out_folder"])
    assert has_raster_output(out_file_list,"Merged_*_CHM.tif"), "out_folder no output!"


# Runs after test_normalized_PC: it reads the normalized tiles that test writes.
def test_rpy_PC2hummock_hollow_stops_on_normalized(tool_r_arguments_integration, tmp_path, capsys):
    """Normalized data has no terrain relief, so the hummock/hollow tool stops without output."""
    args = dict(tool_r_arguments_integration["args_hh"],
                in_las_folder=tool_r_arguments_integration["args_chm_by"]["in_las_folder"],
                out_folder=tmp_path.as_posix())

    with pytest.raises(SystemExit):
        rpy_hh2raster(**args)

    assert "The LiDAR data is normalized" in capsys.readouterr().out
    assert not list(tmp_path.glob("*.tif"))


# CLEANUP TESTS
def test_cleanup_r_output_files(cleanup_r_output_files):
    # Your test code goes here
    # The cleanup will automatically run after the test finishes
    pass


# R TESTS
def test_r_packages():
    """Verify required R packages are available."""
    try:
        from rpy2.robjects.packages import importr
    except Exception as exc:
        pytest.fail(f"rpy2 not available: {exc}")

    packages = [
        "lidR",
        "terra",
        "stars",
        "future",
        "gstat",
        "rlas",
    ]

    missing = []

    for pkg in packages:
        try:
            importr(pkg)
        except Exception:
            missing.append(pkg)

    assert not missing, f"Missing R packages: {', '.join(missing)}"
