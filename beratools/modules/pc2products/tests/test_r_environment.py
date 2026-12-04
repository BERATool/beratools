"""Verify R environment is available."""

import os

import pytest

# Union of the packages the rpy_* tools check for.
REQUIRED = ["lidR", "RCSF", "rlas", "future", "terra", "sp", "raster", "stars", "sf", "gstat",
            "rpart", "ggplot2"]


def test_r_packages():
    # Start R through r_common so R is located and configured before rpy2 loads it.
    # The environment only provides R; install anything missing the same way the tools do.
    from beratools.modules.pc2products import r_common

    try:
        r_common.initialize_r()
        from rpy2.robjects.packages import importr
    except Exception as exc:
        pytest.fail(f"rpy2 not available: {exc}")

    r_common.check_r_packages_installation(REQUIRED)

    missing = []

    for pkg in REQUIRED:
        try:
            importr(pkg)
        except Exception:
            missing.append(pkg)

    assert not missing, (
        f"Missing R packages: {', '.join(missing)}"
    )


INSTALL_LIBRARY = """
import os, sys
from beratools.modules.pc2products import r_common, r_interface
standalone = sys.argv[1] == "standalone"
if standalone:
    # as for an R outside the environment: R starts with the user's library, here a test folder
    os.environ["R_LIBS_USER"] = sys.argv[2]
    r_interface.R_IN_ENV = False
lib = r_common.r_install_library()
print("LIB", lib)
print("FIRST", str(r_common.r(".libPaths()[1]")[0]))
"""


def _install_library(*args):
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-c", INSTALL_LIBRARY, *args], capture_output=True, text=True, timeout=300
    )
    assert result.returncode == 0, result.stderr
    lines = dict(line.split(" ", 1) for line in result.stdout.splitlines() if line[:4] in ("LIB ", "FIRS"))
    return lines["LIB"], lines["FIRST"]


def test_r_install_library_of_environment_r_is_its_own():
    lib, _ = _install_library("environment")
    assert lib.endswith("/library")


def test_r_install_library_of_standalone_r_is_the_user_library(tmp_path):
    """A user can't write to an R in Program Files: install into the user's library, as R does."""
    user_lib = tmp_path / "win-library" / "4.5"
    lib, first = _install_library("standalone", str(user_lib))
    assert user_lib.is_dir()
    assert os.path.samefile(lib, user_lib)
    assert os.path.samefile(first, user_lib)
