"""
The docs sites' addresses: the frame site, and each module's site under /<module>/ of it.

.github/workflows/docs.yml puts the built sites together that way for GitHub Pages; these tests
keep each site's site_url, each module's docs_url and the folder names in line with it.
"""

import json
import re

import pytest

from beratools.core import registry

REPO = registry.PACKAGE_DIR.parent
MODULE_DIRS = sorted(p.parents[1] for p in (registry.PACKAGE_DIR / "modules").glob("*/docs/mkdocs.yml"))


def _setting(path, key):
    match = re.search(rf"^{key}:\s*(\S+)\s*$", path.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"no {key} in {path}"
    return match.group(1)


FRAME_URL = _setting(REPO / "docs" / "mkdocs.yml", "site_url")


@pytest.mark.parametrize("module_dir", MODULE_DIRS, ids=lambda p: p.name)
def test_module_site_is_served_under_the_frame_site(module_dir):
    url = f"{FRAME_URL}{module_dir.name}/"
    assert _setting(module_dir / "docs" / "mkdocs.yml", "site_url") == url
    assert json.loads((module_dir / "tools.json").read_text(encoding="utf-8"))["docs_url"] == url


@pytest.mark.parametrize("module_dir", MODULE_DIRS, ids=lambda p: p.name)
def test_module_folder_is_not_a_frame_page(module_dir):
    # the module's site would replace the frame site's page or folder of that name
    pages = REPO / "docs" / "files"
    assert not (pages / module_dir.name).exists()
    assert not (pages / f"{module_dir.name}.md").exists()


def test_docs_link_to_the_public_repository():
    # the sites are published from BERATool/beratools, so their edit links point there
    assert _setting(REPO / "docs" / "base.yml", "repo_url") == "https://github.com/BERATool/beratools"
