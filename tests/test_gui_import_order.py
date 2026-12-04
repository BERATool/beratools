"""
What the GUI does for the Python of the Windows installer.

- GDAL loads before Qt: the PyQt5 wheel ships an older msvcp140.dll; loaded first, the installer's
  GDAL crashes on import (access violation). The crash needs those wheels, so this checks the order.
- Tools start with -u and -X utf8: unbuffered, so the GUI shows their output as it comes, and in
  UTF-8 mode, as they print symbols such as ✓, which a pipe in the Windows code page can't encode.
  Options, as the installer's Python (with a ._pth file) ignores PYTHONUNBUFFERED and PYTHONUTF8.
  The pipeline's tool runs are checked in test_pipeline.py.
- numba caches outside the install folder: under Program Files a user can't write the cache beside
  the code, and Python's tempfile then retries for ever on Windows, so a tool hangs on import.
"""

import os
import subprocess
import sys

import pytest

from beratools.gui.bt_data import BTData

CODE = """
import sys
import beratools.gui.main
order = list(sys.modules)
print(order.index("osgeo") < order.index("PyQt5"))
"""


def test_gui_imports_gdal_before_qt():
    result = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "True"


def test_gui_starts_tools_unbuffered_in_utf8_mode():
    tool_type, tool_args = BTData().prepare_tool_run("check_seed_line", {"in_line": "a.gpkg"})
    assert tool_type == "python"
    assert tool_args[:3] == ["-u", "-X", "utf8"]



@pytest.mark.skipif(os.name != "nt", reason="the cache folder is set on Windows only")
def test_numba_caches_in_the_user_folder():
    code = "import beratools; from numba.core import config; print(config.CACHE_DIR)"
    env = {k: v for k, v in os.environ.items() if k != "NUMBA_CACHE_DIR"}
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=300, env=env
    )
    assert result.returncode == 0, result.stderr
    cache_dir = result.stdout.strip().splitlines()[-1]
    assert cache_dir.endswith(os.path.join("BERA Tools", "numba_cache"))
    assert cache_dir.startswith(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"))
