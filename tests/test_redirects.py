"""The redirects left at the old beratools/core and beratools/tools paths after the module moves."""

import importlib
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

PACKAGE_DIR = Path(__file__).resolve().parents[1] / "beratools"
REDIRECTS = sorted(
    f"beratools.{folder}.{path.stem}"
    for folder in ("core", "tools")
    for path in (PACKAGE_DIR / folder).glob("*.py")
    if "Deprecated: moved to" in path.read_text(encoding="utf-8")
)


def _left_out_of_the_packages(old_name):
    # a work-in-progress module's redirects are left out of the packages, and of the public repository
    pyproject = tomllib.loads((PACKAGE_DIR.parent / "pyproject.toml").read_text(encoding="utf-8"))
    excludes = pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["exclude"]
    return old_name.replace(".", "/") + ".py" in excludes


def test_redirects_found():
    assert len([name for name in REDIRECTS if not _left_out_of_the_packages(name)]) == 45


@pytest.mark.parametrize("old_name", REDIRECTS)
def test_old_path_warns_and_gives_the_moved_module(old_name):
    # an earlier test may have imported it; drop the old name so its file runs (and warns) again
    sys.modules.pop(old_name, None)
    moved_to = r"import beratools\.modules\.[a-z0-9_]+\.[A-Za-z0-9_]+ instead"
    with pytest.warns(DeprecationWarning, match=moved_to) as caught:
        old = importlib.import_module(old_name)
    new_name = str(caught[0].message).rsplit("import ", 1)[1].removesuffix(" instead")
    assert old is importlib.import_module(new_name)
    assert old_name.rsplit(".", 1)[1] == new_name.rsplit(".", 1)[1]


# algo_geometry loads only shapely; centerline loads spatial_common, which ignores all other warnings
@pytest.mark.parametrize("old_name", ["beratools.core.algo_geometry", "beratools.tools.centerline"])
def test_script_importing_an_old_path_sees_the_warning(tmp_path, old_name):
    # Python shows a DeprecationWarning by default only when it points at __main__, so the warning
    # must point at the script's import line, not at the import machinery
    script = tmp_path / "old_user.py"
    script.write_text(f"import {old_name}\n", encoding="utf-8")
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=True)
    assert f"{script}:1: DeprecationWarning: {old_name} is deprecated" in result.stderr
