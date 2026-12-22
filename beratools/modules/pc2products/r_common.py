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
import re
import subprocess
import sys

import psutil

r = None
robjects = None

# ------------------------------------------------------
# lazy initialization rpy2
# ------------------------------------------------------
def _import_robjects():
    """
    Import rpy2.robjects without the "'sh' is not recognized" message on Windows.

    On import, rpy2 runs `R CMD config --ldflags` to find R's DLL folders. On Windows that
    command is a shell script that needs sh.exe (from Rtools). Without it, cmd prints
    "'sh' is not recognized as an internal or external command" to stderr; rpy2 catches the
    failure and falls back to R_HOME/bin/x64, so the message is noise. Silence that one call.

    When sh.exe is found (e.g. from Git) but make is not, the script exits 0 with no output
    and rpy2 crashes with IndexError instead of falling back. Report that as a failure too.
    """
    if os.name != "nt":
        import rpy2.robjects as robjects_module
        return robjects_module

    check_output = subprocess.check_output

    def quiet_check_output(cmd, *args, **kwargs):
        if "CMD" not in cmd or "config" not in cmd:
            return check_output(cmd, *args, **kwargs)

        kwargs.setdefault("stderr", subprocess.DEVNULL)
        output = check_output(cmd, *args, **kwargs)
        if not output.strip():
            raise subprocess.CalledProcessError(1, cmd, output)
        return output

    subprocess.check_output = quiet_check_output
    try:
        import rpy2.robjects as robjects_module
    finally:
        subprocess.check_output = check_output

    return robjects_module


def r_graphics_enabled():
    """
    Whether R runs interactively, so lidR draws its map of the tiles in an R Graphics window
    while it processes them: set environment variable BERATOOLS_R_GRAPHICS to 1, true or yes.
    """
    return os.environ.get("BERATOOLS_R_GRAPHICS", "").strip().lower() in ("1", "true", "yes")

# The Windows Job Object that limits this process's memory; kept open for the life of the process
_memory_job = None

# Memory a tool may always use beyond what its process has already committed, if the system's
# commit (RAM and pagefile) has room: loading R and lidR, and LiDAR data info on a small sample,
# take 1-3 GB. With the limit at 80% of the free RAM alone, a laptop with 0.9 GB free got 0.7 GB,
# and every LiDAR tool stopped with "memory exhausted" while loading lidR.
MIN_MEMORY_HEADROOM = 4e9


def memory_limit_bytes(own_commit, available_ram, available_commit, fraction=0.8,
                       minimum=MIN_MEMORY_HEADROOM):
    """
    The memory limit for a tool: what its process has committed already (the Job Object counts it)
    plus `fraction` of the free RAM, or plus `minimum` where that is more and the free commit memory
    (RAM and pagefile) allows it; then Windows pages other programs out rather than the tool failing.
    Returns the limit and whether it is above `fraction` of the free RAM (so the tool may page).
    """
    by_ram = fraction * available_ram
    headroom = max(by_ram, min(minimum, fraction * available_commit))
    return own_commit + headroom, headroom > by_ram


def _available_commit():
    """Commit memory free now (RAM and pagefile), in bytes, on Windows."""
    import ctypes
    from ctypes import wintypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
            (n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                                              "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual",
                                              "ullAvailExtendedVirtual")]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return 0.0
    return float(status.ullAvailPageFile)


def limit_memory(fraction=0.8):
    """
    Limit the memory of this process, and of the R workers it starts (see memory_limit_bytes), so a
    tool that needs more fails with R's "cannot allocate" error instead of running the computer out
    of memory (on one machine a by_file run left it 0.42 GB free, and the run then took minutes to
    release its memory when stopped).

    Windows only: the process joins a Job Object whose processes share a memory commit limit; the
    R workers, started by this process, join it too, and any left over end with it. A failure to
    set the limit, or another system, leaves memory unlimited.
    """
    global _memory_job
    if _memory_job is not None or os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                    "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class BASIC_LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    JOB_OBJECT_LIMIT_JOB_MEMORY, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, EXTENDED_LIMIT_INFORMATION = (
        0x200,
        0x2000,
        9,
    )
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    available_ram = psutil.virtual_memory().available
    limit, may_page = memory_limit_bytes(
        psutil.Process().memory_info().private, available_ram, _available_commit(), fraction
    )
    job = None
    try:
        job = kernel32.CreateJobObjectW(None, None)
        info = EXTENDED_LIMIT()
        info.BasicLimitInformation.LimitFlags = (
            JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        info.JobMemoryLimit = int(limit)
        ok = bool(
            job
            and kernel32.SetInformationJobObject(
                job, EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
            )
            and kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
        )
        reason = f"error {ctypes.get_last_error()}"
    except (OSError, ctypes.ArgumentError) as e:
        ok, reason = False, str(e)
    if not ok:
        print(f"[Warning!] Could not limit the tool's memory ({reason}); it runs without a limit.")
        if job:
            kernel32.CloseHandle(job)
        return None
    _memory_job = job
    # "percent", not "%": the GUI reads a "%" in a tool's output as progress
    print(f"Memory limit: {limit / 1e9:.1f} GB for this tool and its R workers "
          f"({available_ram / 1e9:.1f} GB of memory is free now).")
    if may_page:
        print(f"[Warning!] Only {available_ram / 1e9:.1f} GB of memory is free, so the tool may use the "
              "pagefile and run slowly. Close other programs to give it more memory.")

    # Say what to do when the tool stops at the limit, before Python's traceback
    previous_hook = sys.excepthook
    def explain_memory_error(kind, value, tb):
        if any(s in str(value) for s in ("cannot allocate", "bad_alloc", "memory exhausted")):
            print(
                f"\n[Error] The tool needed more memory than its limit of {limit / 1e9:.1f} GB and stopped. "
                "Close other programs, use tiling 'tiling' or 'auto' instead of 'by_file', or use fewer "
                "processes.",
                flush=True,
            )
        previous_hook(kind, value, tb)
    sys.excepthook = explain_memory_error
    return limit

# A character R wrote as its code point because the console's code page can't encode it
_R_CODE_POINT = re.compile(r"<U\+([0-9A-Fa-f]{4,6})>")

def decode_r_code_points(text):
    """R's output with its "<U+26A0>" code points turned back into the characters, such as ⚠."""
    return _R_CODE_POINT.sub(lambda m: chr(int(m.group(1), 16)), text)

def initialize_r():
    global r
    global robjects

    if r is not None:
        return
    # One OpenBLAS thread before rpy2 starts R, also when r_interface (which sets it) isn't imported
    # first; see r_interface
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    # Locate R, set up its DLL path and isolate its library before rpy2 starts R,
    # whichever module calls first.
    import beratools.modules.pc2products.r_interface  # noqa: F401

    # Importing rpy2.robjects starts R, whose startup on Windows raises access violations that it
    # catches itself; see faulthandler_pause
    from beratools.utility.faulthandler_pause import faulthandler_paused

    with faulthandler_paused():
        robjects_module = _import_robjects()
    import logging
#   suppresses output only during the import/startup phase,
#   then restores normal printing for the rest of the test run.
    logging.getLogger("rpy2").setLevel(logging.CRITICAL)
    logging.getLogger("rpy2.situation").disabled = True
    logging.getLogger("rpy2.rinterface_lib").disabled = True
    logging.getLogger("rpy2.rinterface_lib.embedded").disabled = True

    from rpy2.rinterface_lib import callbacks

    orig_print = callbacks.consolewrite_print
    orig_warn = callbacks.consolewrite_warnerror

    callbacks.consolewrite_print = lambda x: None
    callbacks.consolewrite_warnerror = lambda x: None

    # R in python.exe takes Windows' code page (such as 1252), not the UTF-8 that R.exe and Rscript
    # declare in their manifests, so it writes the characters it can't encode there as code points:
    # lidR's "state ⚠" comes out as "state <U+26A0>". They are turned back into the characters here,
    # as the streams are UTF-8 (below). Switching R to a UTF-8 locale instead crashed
    # readLAScatalog.
    callbacks.consolewrite_print = lambda s: orig_print(decode_r_code_points(s))
    callbacks.consolewrite_warnerror = lambda s: orig_warn(decode_r_code_points(s))
    robjects = robjects_module
    r = robjects.r

    # Run R non-interactively, as Rscript does. lidR then reports each tile as a line on stdout
    # ("Chunk 3 of 7 (42.9%): state ✓"), which the GUI reads as progress. Interactive, it draws a
    # progress bar with the 'progress' package when that is installed, which didn't show under the
    # GUI. (The "[  ] -2147483648% ETA: -2147483648s" bars seen while retiling come from rlas's
    # reader, not from lidR or 'progress'; the GUI drops them.) Interactive is also what makes lidR
    # draw its map of the tiles in an R Graphics window, so BERATOOLS_R_GRAPHICS=1 keeps R
    # interactive for it; the GUI's progress bar then follows lidR's text bar, which works without
    # 'progress' installed.
    # The lines hold symbols a Windows pipe's code page can't encode, so the output is UTF-8.
    from rpy2.rinterface_lib import openrlib
    openrlib.rlib.R_Interactive = r_graphics_enabled()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    # quick startup test
    try:
        r_version = str(r("R.version.string")[0])
        print(f"Connected to: {r_version}")
    except Exception as e:
        raise RuntimeError(
        f"R was located but rpy2 could not connect to it:\n{e}"
            )
    # Every R tool starts R here, so this is where it gets its memory limit
    limit_memory()

def r_processes_by_memory(processes, worker_bytes, tasks):
    """
    Workers for an R job whose memory per worker is known: as many as requested (all CPU
    cores if processes <= 0), limited by the CPU cores, the number of tasks and the free memory.
    60% of the free memory is shared out, leaving room for the system and other programs.
    """
    cpu_count = os.cpu_count() or 1
    requested = processes if processes > 0 else cpu_count
    by_memory = int(psutil.virtual_memory().available * 0.6 // worker_bytes)
    workers = max(1, min(requested, cpu_count, tasks, by_memory))
    print(f"R workers: {workers} (smallest of: requested {requested}, CPU cores {cpu_count}, "
          f"tiles {tasks}, free memory for {by_memory} at {worker_bytes / 1e9:.2f} GB each)")
    return workers

def r_max_workers(processes):
    """
    Most R workers for the tiled LiDAR tools: as many as requested (all CPU cores if
    processes <= 0), at most the CPU cores. apply_tiling in R then uses as many of them as the
    free memory allows for the tiles.
    """
    cpu_count = os.cpu_count() or 1
    return min(processes if processes > 0 else cpu_count, cpu_count)

# How the LiDAR tools split a catalog; see apply_tiling in r_scripts_collection.r
TILING_OPTIONS = ("auto", "by_file", "tiling")

def check_tiling(tiling):
    if tiling not in TILING_OPTIONS:
        raise ValueError(f"tiling must be one of {TILING_OPTIONS}, got {tiling!r}")
    return str(tiling)

def free_memory():
    """Free memory in bytes, which R shares out to size the LiDAR tiles."""
    return float(psutil.virtual_memory().available)

def check_las_files_existence(folder):
    if not os.path.exists(folder):
        print(f"Error! Cannot locate LiDAR folder({folder}), please check.")
        exit()
    else:
        found = False
        for files in os.listdir(folder):
            if files.endswith(".las") or files.endswith(".laz"):
                found = True
                break
        if not found:
            print(f"Error! Cannot locate input LAS/LAZ file(s) in {folder}, please check!")
            exit()

def check_las_out_folder_existence(folder):
    if not os.path.exists(folder):
        print("Warning! Cannot locate LiDAR output folder, will be created.")
        os.makedirs(folder, exist_ok=True)


# R packages the LiDAR tools that start R workers use when installed, and run without: with
# future.mirai the workers are mirai daemons, which lidR keeps busy on Windows where future's
# multisession left many idle (see start_workers in r_scripts_collection.r)
OPTIONAL_WORKER_PACKAGES = ['future.mirai']


def r_install_library():
    """
    The R library the tools install missing R packages into.

    An R inside the conda/pixi environment: that R's own library, which keeps the packages in the
    environment. A standalone R (one from CRAN, as the Windows installer users have): the user's
    library (R_LIBS_USER, such as %LOCALAPPDATA%/R/win-library/4.5), as R itself does, since a user
    can't write to an R in Program Files. It is created if missing and put first in .libPaths(),
    as R only adds it at startup when it exists.
    """
    initialize_r()
    from beratools.modules.pc2products import r_interface

    if r_interface.R_IN_ENV:
        return str(r('normalizePath(file.path(R.home(), "library"), winslash = "/")')[0])
    return str(r(
        """local({
            lib <- path.expand(strsplit(Sys.getenv("R_LIBS_USER"), .Platform$path.sep)[[1]][1])
            dir.create(lib, recursive = TRUE, showWarnings = FALSE)
            .libPaths(c(lib, .libPaths()))
            normalizePath(lib, winslash = "/")
        })"""
    )[0])


def check_r_packages_installation(packages, optional=()):
    """
    Install the R packages in packages that are missing, stopping if one can't be installed.
    The packages in optional are installed too when missing, but a tool runs without them, so
    if they can't be installed (no internet, say) it only warns.
    """
    initialize_r()
    from rpy2.robjects import StrVector
    from rpy2.robjects.packages import importr, isinstalled

    print("Checking R packages....")
    cran_names_to_install = [
        pkg for pkg in packages
        if not isinstalled(pkg)
    ]
    optional_missing = [pkg for pkg in optional if not isinstalled(pkg)]

    if not cran_names_to_install:
        if optional_missing:
            _install_optional_r_packages(optional_missing)
        print("Checking R packages....Done")
        return

    utils = importr('utils')

    utils.chooseCRANmirror(ind=12)  # select the 12th mirror in the list: Canada

    r_lib = r_install_library()
    print(f"Installing missing R packages into {r_lib}: {', '.join(cran_names_to_install)}")

    need_fasterRaster = False
    if 'fasterRaster' in cran_names_to_install:
        cran_names_to_install.remove('fasterRaster')
        need_fasterRaster = True
    if cran_names_to_install:
        utils.install_packages(StrVector(cran_names_to_install), lib=r_lib)

    if need_fasterRaster:
        devtools=importr('devtools')
        devtools.install_github("adamlilith/fasterRaster", dependencies=True, lib=r_lib)

    still_missing = [pkg for pkg in packages if not isinstalled(pkg)]
    if still_missing:
        raise RuntimeError(
            f"R packages could not be installed into {r_lib}: {', '.join(still_missing)}"
        )
    if optional_missing:
        _install_optional_r_packages(optional_missing)

    print("Checking R packages....Done")


def _install_optional_r_packages(packages):
    """Install optional R packages (see r_install_library), only warning on failure."""
    from rpy2.robjects import StrVector
    from rpy2.robjects.packages import importr, isinstalled

    r_lib = r_install_library()
    print(f"Installing optional R packages into {r_lib}: {', '.join(packages)}")
    try:
        utils = importr('utils')
        utils.chooseCRANmirror(ind=12)
        utils.install_packages(StrVector(packages), lib=r_lib)
    except Exception as e:
        print(f"Warning! Could not install {', '.join(packages)} ({e}); the tool runs without it.")
        return
    missing = [pkg for pkg in packages if not isinstalled(pkg)]
    if missing:
        print(f"Warning! Could not install {', '.join(missing)}; the tool runs without it.")


def bool2Rbool(value):
    initialize_r()
    from rpy2.robjects import BoolVector
    if isinstance(value, bool):
        return BoolVector([bool(value)])
    if isinstance(value, str):
        v = value.strip().lower()
        if v == "true":
            return BoolVector([True])
        if v == "false":
            return BoolVector([False])
    raise ValueError(
        f"Cannot convert {value!r} ({type(value).__name__}) to R logical"
    )

def float2Rfloat(value):
    initialize_r()
    from rpy2.robjects import FloatVector
    if isinstance(value, (float, int)):
        return FloatVector([float(value)])

    if isinstance(value, str):
        return FloatVector([float(value)])

    raise ValueError(
        f"Cannot convert {value!r} ({type(value).__name__}) to R numeric"
    )
def int2Rint(value):
    initialize_r()
    from rpy2.robjects import IntVector
    if isinstance(value, int):
        return IntVector([value])

    if isinstance(value, str):
        return IntVector([int(value)])

    raise ValueError(
        f"Cannot convert {value!r} ({type(value).__name__}) to R integer"
    )