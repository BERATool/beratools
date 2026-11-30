"""
Copyright (C) 2025 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Description:
    faulthandler_paused(): faulthandler off for a block of code, and back on after if it was on.

    On Windows, faulthandler (on under pytest, or with python -X faulthandler) sees every access
    violation before the program's own handlers do, also one the program raises on purpose and
    catches itself, and prints "Windows fatal exception: access violation" with a traceback, though
    nothing failed. Three imports do that: rpy2.robjects, which starts R, scipy.fft (scipy's
    compiled FFT, imported by xrspatial through dask), and scipy.stats (through scipy.optimize, in
    the PAR analysis). They run with faulthandler paused, so the message isn't printed for them,
    while it still reports a real crash anywhere else.
"""

import faulthandler
from contextlib import contextmanager


@contextmanager
def faulthandler_paused():
    on = faulthandler.is_enabled()
    faulthandler.disable()
    try:
        yield
    finally:
        if on:
            try:
                faulthandler.enable(all_threads=True)
            except (AttributeError, OSError, RuntimeError, ValueError):  # stderr without a file
                pass
