"""Test configuration for the Raster2Products tests."""

import logging
import os
import warnings

import pytest

# Test the work-in-progress modules and tools too (see core/registry.py)
os.environ["BERATOOLS_WIP"] = "1"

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


@pytest.fixture(scope="session")
def available_cpu_cores():
    return os.cpu_count()