"""
Deprecated: moved to beratools.modules.pc2products.

Kept so old imports keep working, with a DeprecationWarning, until it is removed.
"""

import sys
import warnings

from beratools.modules.pc2products import rpy_seismic_line_analysis as _moved

# skip_file_prefixes points the warning at the importing line, past the import machinery, so a
# script that imports this old path sees it
warnings.warn(
    f"{__name__} is deprecated and will be removed in a future release; import {_moved.__name__} instead",
    DeprecationWarning,
    stacklevel=2,
    skip_file_prefixes=("<frozen importlib",),
)
sys.modules[__name__] = _moved
