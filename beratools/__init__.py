import os as _os

# numba (cache=True, as in xarray-spatial) caches compiled functions in __pycache__ beside their code
# and first checks it can write a temporary file there. Under Program Files (the Windows installer)
# it can't, and on Windows Python's tempfile takes the PermissionError for a name already taken and
# retries up to TMP_MAX (2**31 - 1) times, so a tool hangs while importing. Cache in the user's
# folder instead. Here, as every tool, the GUI and the CLI import beratools before numba.
if _os.name == "nt" and "NUMBA_CACHE_DIR" not in _os.environ:
    _os.environ["NUMBA_CACHE_DIR"] = _os.path.join(
        _os.environ.get("LOCALAPPDATA") or _os.path.expanduser("~"), "BERA Tools", "numba_cache"
    )

__author__ = """Applied Geospatial Research Group"""
__email__ = 'appliedgrg@gmail.com'
# The one place the version is set: the packages, the GUI's About box and each module's
# requires_frame check read it. Bump it for each release (see the maintainer guide), and set
# "version" in every module's tools.json to the same (tests/test_registry.py checks it).
__version__ = "0.7.1"
__license__ = "GPL-3.0-or-later"
__copyright__ = "Copyright (c) AppliedGRG"
__status__ = "Pre-Alpha"
__url__ = "https://github.com/BERATool/beratools"
__all__ = ["tools", "gui"]
