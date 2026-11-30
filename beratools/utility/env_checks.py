"""Environment validation helpers for BERA Tools."""

from __future__ import annotations

import os
import sys
import warnings
from pathlib import Path


def get_gdal_proj_env_warning() -> str | None:
    """Return a Windows-only GDAL/PROJ environment warning message, or None."""
    if not sys.platform.startswith("win"):
        return None

    gdal_data_env = os.environ.get("GDAL_DATA")
    proj_lib_env = os.environ.get("PROJ_LIB")
    if not (gdal_data_env or proj_lib_env):
        return None

    prefix_path = Path(sys.prefix).resolve()
    mismatches: list[tuple[str, str]] = []

    if gdal_data_env:
        gdal_path = Path(gdal_data_env).resolve()
        if not gdal_path.is_relative_to(prefix_path):
            mismatches.append(("GDAL_DATA", gdal_data_env))

    if proj_lib_env:
        proj_path = Path(proj_lib_env).resolve()
        if not proj_path.is_relative_to(prefix_path):
            mismatches.append(("PROJ_LIB", proj_lib_env))

    if not mismatches:
        return None

    mismatch_details = "\n".join(
        f"{env_name:<9}: {env_value}" for env_name, env_value in mismatches
    )

    return (
        "[GDAL/PROJ Warning] Potential env mismatch\n"
        f"Python env: {sys.prefix}\n"
        f"{mismatch_details}\n"
        "If you encounter GDAL/PROJ errors, ensure these env paths belong to this Python environment."
    )


def warn_gdal_proj_env() -> None:
    """Emit a warning for CLI/headless usage if GDAL/PROJ env vars look mismatched."""
    warning_message = get_gdal_proj_env_warning()
    if warning_message:
        warnings.warn(warning_message)

def configure_gdal_proj_environment():
    """Set GDAL_DATA and PROJ_LIB for Conda environments."""
    prefix = Path(sys.prefix)

    if sys.platform.startswith("win"):
        gdal_data = prefix / "Library" / "share" / "gdal"
        proj_data = prefix / "Library" / "share" / "proj"
    else:
        gdal_data = prefix / "share" / "gdal"
        proj_data = prefix / "share" / "proj"

    if not os.environ.get("GDAL_DATA") and gdal_data.exists():
        os.environ["GDAL_DATA"] = str(gdal_data)

    if not os.environ.get("PROJ_LIB") and proj_data.exists():
        os.environ["PROJ_LIB"] = str(proj_data)

    print(f"GDAL_DATA = {os.environ.get('GDAL_DATA')}")
    print(f"PROJ_LIB  = {os.environ.get('PROJ_LIB')}")


def put_conda_dlls_on_path() -> None:
    """
    Put the conda environment's DLL folders at the front of PATH on Windows.

    Activating the environment sets them; started without it (e.g. from an IDE), numpy's MKL can
    load an older VC++ runtime from another conda install on PATH and Python stops with
    0xC06D007F. The folders are moved to the front even when PATH has them, as an IDE may list
    them after another conda install. Call this before numpy is imported. Processes started later
    inherit the PATH.
    """
    if os.name != "nt":
        return
    prefix = Path(sys.prefix)
    folders = [str((prefix / d).resolve()) for d in (".", "Library/mingw-w64/bin", "Library/usr/bin",
                                                     "Library/bin", "Scripts")]
    folders = [f for f in folders if os.path.isdir(f)]
    wanted = {f.lower() for f in folders}
    rest = [p for p in os.environ.get("PATH", "").split(os.pathsep)
            if p and p.rstrip("\\").lower() not in wanted]
    os.environ["PATH"] = os.pathsep.join(folders + rest)
