"""
Copyright (C) 2025 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Author: Maverick Fong

Description:
    This script is helper tools for execute the R scripts.

    Webpage: https://github.com/BERATool/beratools

"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

# One OpenBLAS (and OpenMP) thread, set before R or numpy loads OpenBLAS and passed on to the R
# workers. With one per CPU core, each process reserves a buffer per thread that it never uses
# (~6 GB per process on a 20-core machine), which counts against Windows' memory commit and the
# tools' memory limit (see r_common.limit_memory). The LiDAR tools don't use threaded linear algebra.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")


def _version_key(r_home):
    """(4, 5, 10) for R-4.5.10, so that 4.5.10 sorts after 4.5.3."""
    parts = Path(r_home).name.removeprefix("R-").split(".")
    return tuple(int(part) if part.isdigit() else -1 for part in parts)


def _registry_r_homes():
    """The InstallPath of each R that R's Windows installer registered, for all users or this one."""
    if os.name != "nt":
        return []
    import winreg

    homes = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for base in (r"SOFTWARE\R-core\R", r"SOFTWARE\R-core\R64"):
            try:
                key = winreg.OpenKey(hive, base, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
            except OSError:
                continue
            # the current version's InstallPath, and one subkey per installed version
            keys = [key]
            i = 0
            while True:
                try:
                    keys.append(winreg.OpenKey(key, winreg.EnumKey(key, i)))
                except OSError:
                    break
                i += 1
            for k in keys:
                with k:
                    try:
                        homes.append(winreg.QueryValueEx(k, "InstallPath")[0])
                    except OSError:
                        pass
    return homes


def windows_r_homes():
    """
    The R installs from CRAN's Windows installer, newest first.

    From the registry, and from the installer's default folders: Program Files for all users, and
    %LOCALAPPDATA%/Programs for one user (installed without administrator rights).
    """
    candidates = [Path(home) for home in _registry_r_homes()]
    roots = [Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "R"]
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "R")
    for root in roots:
        if root.is_dir():
            candidates.extend(root.glob("R-*"))

    homes = {}
    for candidate in candidates:
        if (candidate / "bin" / "R.exe").exists():
            homes.setdefault(os.path.normcase(str(candidate.resolve())), candidate)
    return sorted(homes.values(), key=_version_key, reverse=True)


def configure_r_environment():
    """Locate and configure R before importing rpy2."""
    # --------------------------------------------------
    # 1. Existing R_HOME
    # --------------------------------------------------
    r_home = os.environ.get("R_HOME")

    if r_home:
        r_bin = Path(r_home) / "bin"

        if (r_bin / "R.exe").exists() or (r_bin / "R").exists():
            return str(r_home)

    # --------------------------------------------------
    # 2. R on PATH
    # --------------------------------------------------
    r_exe = shutil.which("Rscript") or shutil.which("R")

    if r_exe:
        try:
            # Ask R for its home: on Linux/conda, bin/R is a wrapper script and
            # the real R_HOME is <prefix>/lib/R, not the parent of bin/
            r_home = subprocess.check_output(
                [r_exe, "RHOME"],
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()

            if r_home:
                os.environ["R_HOME"] = r_home
                return r_home

        except Exception:
            pass

    # --------------------------------------------------
    # 3. Conda / Pixi installed R
    # --------------------------------------------------
    python_exe = Path(sys.executable)
    candidates = [
        # Windows conda/pixi
        python_exe.parent / "Lib" / "R",
    # Linux/macOS conda/pixi
    python_exe.parent.parent / "lib" / "R",
    # Alternate pixi layouts
    Path(sys.prefix) / "lib" / "R",
    Path(sys.prefix) / "Lib" / "R",
    ]
    for candidate in candidates:
        if (
                (candidate / "bin" / "R.exe").exists()
                or
                (candidate / "bin" / "R").exists()
        ):
            os.environ["R_HOME"] = str(candidate)
            return str(candidate)

    # --------------------------------------------------
    # 4. R from CRAN's Windows installer, newest first
    # --------------------------------------------------
    for r_home in windows_r_homes():
        os.environ["R_HOME"] = str(r_home)
        return str(r_home)

    # --------------------------------------------------
    # 5. Diagnostics
    # --------------------------------------------------
    print("sys.executable =", sys.executable)
    print("sys.prefix =", sys.prefix)
    print("R_HOME =", os.environ.get("R_HOME"))
    print("which R =", shutil.which("R"))
    print("which Rscript =", shutil.which("Rscript"))

    raise RuntimeError(
        "\n"
        "R installation not found.\n\n"
        "The PC2Products (LiDAR) tools need R 4.5:\n"
        "- Windows: install R 4.5 from https://cran.r-project.org/bin/windows/base/ with the default\n"
        "  options, then start BERA Tools again.\n"
        "- Other systems: install R 4.5 from https://cran.r-project.org/\n"
        "- In a conda or pixi environment: conda install -c conda-forge r-base rpy2\n"
    )


def isolate_env_r_library(r_home):
    """
    Keep the environment's R from using the user's personal R library.

    R adds the personal library (R_LIBS_USER, e.g. %LOCALAPPDATA%/R/win-library/4.5 on
    Windows) ahead of its own library. For an R installed in the conda/pixi environment,
    that would load packages installed for a separate R and stop the tools from installing
    into the environment. A non-existent R_LIBS_USER is dropped from .libPaths(), leaving
    only the environment's library. A standalone R (outside the environment) is left alone.
    """
    try:
        in_env = Path(r_home).resolve().is_relative_to(Path(sys.prefix).resolve())
    except OSError:
        in_env = False

    if in_env:
        os.environ["R_LIBS_USER"] = "NULL"
        os.environ.pop("R_LIBS", None)

    return in_env


# ------------------------------------------------------
# Configure R BEFORE importing rpy2
# ------------------------------------------------------
R_HOME = configure_r_environment()
R_IN_ENV = isolate_env_r_library(R_HOME)
env_root = Path(sys.executable).parent

conda_r = env_root / "Scripts" / "R.exe"
print("=" * 60)
print("R CONFIGURATION")
print("=" * 60)
print(f"R_HOME      : {os.environ.get('R_HOME')}")
print(f"Conda R.exe : {conda_r}")
print(f"Exists      : {conda_r.exists()}")
print(f"R library   : {'environment only' if R_IN_ENV else 'R defaults (R is outside the environment)'}")
print("=" * 60)


extra_dirs = [
    env_root / "Library" / "bin",
    env_root / "Library" / "mingw-w64" / "bin",
    env_root / "Library" / "usr" / "bin",
    env_root / "Scripts",
    Path(R_HOME) / "bin",
    Path(R_HOME) / "bin" / "x64",
]

for d in extra_dirs:
    if d.exists():
        try:
            os.add_dll_directory(str(d))
        except Exception:
            pass

        os.environ["PATH"] = (
            str(d)
            + os.pathsep
            + os.environ.get("PATH", "")
        )

# R runs commands through cmd.exe, which runs conda's AutoRun hook (from "conda init") when the
# process was not started from an activated conda shell. The hook calls DOSKEY from System32 and
# prints "'DOSKEY' is not recognized" when System32 is not on PATH, as in some GUI launches.
if os.name == "nt":
    system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    if not any(p.rstrip("\\").lower() == system32.lower() for p in os.environ["PATH"].split(os.pathsep)):
        os.environ["PATH"] += os.pathsep + system32

os.environ["RPY2_CFFI_MODE"] = "ABI"