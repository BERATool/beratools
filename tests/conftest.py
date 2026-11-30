"""Test configuration file for the BERA Tools package."""

import logging
import os
import sys
import warnings
from pathlib import Path

import pytest

sys.path.insert(0, Path(__file__).parents[1].as_posix())

# Test the work-in-progress modules and tools too (see core/registry.py); set before the registry
# loads, and inherited by the tool processes the tests start
os.environ["BERATOOLS_WIP"] = "1"


def pytest_configure(config):
    # Ignore the FutureWarning for the specific warning from osgeo.osr
    warnings.simplefilter("ignore", category=FutureWarning)
    warnings.simplefilter("ignore", category=DeprecationWarning)  # networkit

    # Set the global logging level to ERROR to suppress DEBUG and INFO logs
    logging.basicConfig(level=logging.ERROR)

    # Set logger to ERROR to suppress debug logs
    logging.getLogger("pyogrio").setLevel(logging.ERROR)
    logging.getLogger("rasterio").setLevel(logging.ERROR)
    logging.getLogger("rasterio.env").setLevel(logging.ERROR)
    logging.getLogger("beratools.external.polygon_centerline._src").setLevel(logging.ERROR)
    logging.getLogger("pyproj").setLevel(logging.WARNING)


# Fixture to get the path to the 'data' directory
@pytest.fixture
def testdata_dir():
    return Path(__file__).resolve().parents[1] / "beratools" / "modules" / "mapping" / "tests" / "data"


@pytest.fixture(scope="session")
def available_cpu_cores():
    return os.cpu_count()
