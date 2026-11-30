"""Test configuration for the PC2Products tests."""

import logging
import os
import time
import warnings
from pathlib import Path

import pytest
from synthetic_data import make_dtw_data, make_seismic_line_data, make_surface_water_data

# Test the work-in-progress modules and tools too (see core/registry.py)
os.environ["BERATOOLS_WIP"] = "1"

# This module's sample data, in tests/data next to this file
DATA_DIR = Path(__file__).resolve().parent / "data"


def pytest_configure(config):
    warnings.simplefilter("ignore", category=FutureWarning)
    warnings.simplefilter("ignore", category=DeprecationWarning)
    # Set the global logging level to ERROR to suppress DEBUG and INFO logs
    logging.basicConfig(level=logging.ERROR)

    # Set logger to ERROR to suppress debug logs
    logging.getLogger("pyogrio").setLevel(logging.ERROR)
    logging.getLogger("rasterio").setLevel(logging.ERROR)
    logging.getLogger("rasterio.env").setLevel(logging.ERROR)
    logging.getLogger("beratools.external.polygon_centerline._src").setLevel(logging.ERROR)
    logging.getLogger("pyproj").setLevel(logging.WARNING)


@pytest.fixture
def testdata_dir():
    return DATA_DIR


@pytest.fixture(scope="session")
def available_cpu_cores():
    return os.cpu_count()

# ---------------------------------------------------------------------------
# PC2Products (R) tools
# ---------------------------------------------------------------------------

# Integration arguments: each tool uses original inputs
@pytest.fixture
def tool_r_arguments_integration(testdata_dir, available_cpu_cores):
    return {
        "args_rpy_dtm": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR','Raster_Output').as_posix()}",
            "style": "tin",
        },
        "args_dsm_by": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Raster_Output').as_posix()}",
            "style": "tin",
        },
        "args_las_info": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
        },
        "args_find_cellsize": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
        },

      "args_hh": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Raster_Output').as_posix()}",
            "Smooth_by": "median",
            "Min_ws": 3.0,
            "lawn_range": 0.1,
            "cell_size":0,
      },
        "args_classify_gnd_csf":{
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Classified_PC').as_posix()}",
            "slope":False,
            "class_threshold":0.3,
            "cloth_resolution":1.0,
            "rigidness":1,
        },
        "args_normalized_PC": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Normalized_PC').as_posix()}",
            "style": "tin"
        },
        "args_chm_by": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR', 'Normalized_PC').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Raster_Output').as_posix()}",
            "style": "tin",
        }
    }


# Workflow arguments: chained outputs
@pytest.fixture
def tool_arguments_r_workflow(testdata_dir, available_cpu_cores):
    return {
        "args_classify_gnd_csf":{
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Classified_PC').as_posix()}",
            "slope":False,
            "class_threshold":0.3,
            "cloth_resolution":1.0,
            "rigidness":1,
        },
        "args_rpy_dtm": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Raster_Output').as_posix()}",
            "style": "tin",
        },
        "args_dsm_by": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Raster_Output').as_posix()}",
            "style": "tin",
        },
        "args_las_info": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
        },
        "args_find_cellsize": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
        },
        "args_hh": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Raster_Output').as_posix()}",
            "Smooth_by": "median",
            "Min_ws": 3.0,
            "lawn_range": 0.1,
            "cell_size": 0,
        },
        "args_normalized_PC":{
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Normalized_PC').as_posix()}",
            "style":"tin"
        },
        "args_chm_by": {
            "in_las_folder": f"{testdata_dir.joinpath('LiDAR', 'Normalized_PC').as_posix()}",
            "out_folder": f"{testdata_dir.joinpath('LiDAR', 'Raster_Output').as_posix()}",
            "style": "tin",
        }
    }


@pytest.fixture
def raster_output_dir(testdata_dir):
    return testdata_dir.joinpath("LiDAR", "Raster_Output")

@pytest.fixture
def classified_output_dir(testdata_dir):
    return testdata_dir.joinpath("LiDAR", "Classified_PC")

@pytest.fixture
def normalized_output_dir(testdata_dir):
    return testdata_dir.joinpath("LiDAR", "Normalized_PC")


@pytest.fixture
def cleanup_r_output_files(raster_output_dir, classified_output_dir, normalized_output_dir):
    """Fixture to clean up generated output files after the test."""
    yield  # Yield here allows the test to run first
    time.sleep(1)  # Wait a little to allow file system operations to complete
    # R tool outputs (tiles, merged rasters, VRTs); temp.txt keeps the folder tracked in git
    raster_outputs = [ f for f in raster_output_dir.glob("*") if f.is_file() ]
    pc_outputs = [f for f in classified_output_dir.glob("*") if f.is_file()
                  and f.name and (f.suffix == ".las" or f.suffix == ".laz")]
    pc_outputs =pc_outputs+ [f for f in normalized_output_dir.glob("*") if f.is_file()
                  and f.name and (f.suffix == ".las" or f.suffix == ".laz")]
    for file_path in [*raster_outputs, *pc_outputs]:
        if file_path.exists():
            file_path.unlink()
            assert not file_path.exists(), f"Failed to remove {file_path}"


# Synthetic inputs for the surface water, depth-to-water and seismic line tests (see synthetic_data.py)
@pytest.fixture
def seismic_line_data(tmp_path):
    return make_seismic_line_data(tmp_path / "seismic_line_inputs")


@pytest.fixture
def surface_water_data(tmp_path):
    return make_surface_water_data(tmp_path / "surface_water_inputs")


@pytest.fixture
def dtw_data(tmp_path):
    return make_dtw_data(tmp_path / "dtw_inputs")