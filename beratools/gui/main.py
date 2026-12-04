"""
Copyright (C) 2025 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Author: Richard Zeng

Description:
    This script is part of the BERA Tools.
    Webpage: https://github.com/BERATool/beratools

    Main entry point of BERA Tools.
"""
## Set GDAL_DATA path to avoid GDAL
# warning: Warning 3: Cannot find gdalvrt.xsd (GDAL_DATA is not defined)#
import os
import pathlib
import sys

# Configure GDAL immediately
env_root = pathlib.Path(sys.executable).parent

gdal_data = env_root / "Library" / "share" / "gdal"
if gdal_data.exists():
    os.environ["GDAL_DATA"] = str(gdal_data)

proj_data = env_root / "Library" / "share" / "proj"
if proj_data.exists():
    os.environ["PROJ_LIB"] = str(proj_data)

# The environment's DLL folders go first on PATH, for a start without activating it (e.g. from an
# IDE); the tools the GUI starts inherit this PATH
from beratools.utility.env_checks import put_conda_dlls_on_path  # noqa: E402

put_conda_dlls_on_path()

# GDAL before Qt. The PyQt5 wheel ships its own, older msvcp140.dll (PyQt5/Qt5/bin); loaded first,
# it is the one GDAL gets, and the GDAL wheel of the Windows installer then crashes on import
# (access violation, 0xC0000005). Loaded first, GDAL gets the system's current runtime.
from osgeo import gdal  # noqa: E402, F401

# Import after environment variables are set
from beratools.gui.bt_gui_main import runner  # noqa: E402


def gui_main():
    runner()

if __name__ == "__main__":
    runner()
