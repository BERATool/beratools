"""
Work-in-progress modules and tools: left out of the registry and of the packages until released.

See "Work in progress" in docs/files/developer/add_new_tool.md.
"""

import ast
import json
import re
import tomllib

import pytest
from test_registry import _module, _tool, _write

from beratools.core import registry

REPO = registry.PACKAGE_DIR.parent


def _repo_modules():
    for path in registry.module_files():
        yield path.parent, json.loads(path.read_text(encoding="utf-8"))


# --- the registry ---------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "enabled"), [("1", True), (" 1 ", True), ("0", False), ("", False)])
def test_flag_is_read_from_the_environment(monkeypatch, value, enabled):
    monkeypatch.setenv(registry.WIP_ENV, value)
    assert registry.wip_enabled() is enabled


def test_flag_off_when_unset(monkeypatch):
    monkeypatch.delenv(registry.WIP_ENV, raising=False)
    assert registry.wip_enabled() is False


def _wip_tool(name, entry="json:dumps"):
    tool = _tool(name)
    tool["status"] = "wip"
    tool["entry"] = entry
    return tool


def test_wip_tool_is_left_out_but_its_module_loads(tmp_path):
    path = _write(tmp_path, _module("alpha", tools=[_tool("alpha"), _wip_tool("beta")]))
    assert list(registry.load_registry([path], wip=False).by_api()) == ["alpha_tool"]
    assert list(registry.load_registry([path], wip=True).by_api()) == ["alpha_tool", "beta_tool"]


def test_wip_module_leaves_out_every_tool(tmp_path):
    module = _module("alpha", tools=[_tool("alpha", params=None)])
    module["tools"][0]["entry"] = "json:dumps"
    module["status"] = "wip"
    path = _write(tmp_path, module)
    off = registry.load_registry([path], wip=False)
    assert off.toolbox == [] and off.errors == []
    on = registry.load_registry([path], wip=True)
    assert on.tool("alpha_tool")["status"] == "wip"


def test_wip_tool_without_its_code_is_left_out_even_with_the_flag(tmp_path):
    # an installed copy has the tool in tools.json but not its code (it is excluded from the packages)
    path = _write(
        tmp_path, _module("alpha", tools=[_tool("alpha"), _wip_tool("beta", "no_such_pkg.mod:run")])
    )
    reg = registry.load_registry([path], wip=True)
    assert list(reg.by_api()) == ["alpha_tool"]
    assert reg.errors == []


def test_hidden_wip_tool_still_clashes(tmp_path):
    first = _write(tmp_path, _module("alpha", tools=[_wip_tool("alpha")]))
    second = _write(tmp_path, _module("beta", tools=[_tool("alpha")]))
    reg = registry.load_registry([first, second], wip=False)
    assert reg.toolbox == []
    assert "already used by module 'alpha'" in reg.errors[0]


def test_unknown_status_is_rejected(tmp_path):
    module = _module("alpha")
    module["tools"][0]["status"] = "beta"
    reg = registry.load_registry([_write(tmp_path, module)])
    assert reg.toolbox == []
    assert "status" in reg.errors[0]


# --- the packages ---------------------------------------------------------------------------


def _pyproject_excludes():
    targets = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"]["build"]
    sdist, wheel = (targets["targets"][t]["exclude"] for t in ("sdist", "wheel"))
    return [p for p in sdist if "*" not in p], [p for p in wheel if "*" not in p]


def _installer_excludes():
    text = (REPO / "packaging" / "build.ps1").read_text(encoding="utf-8")
    block = re.search(r"\$wipPaths = @\((.*?)\)", text, re.DOTALL)
    assert block, "no $wipPaths list in packaging/build.ps1"
    return re.findall(r'"([^"]+)"', block.group(1))


def _excluded(rel_path, excludes):
    return any(rel_path == p or rel_path.startswith(p + "/") for p in excludes)


def test_wheel_sdist_and_installer_leave_out_the_same_paths():
    sdist, wheel = _pyproject_excludes()
    assert sdist == wheel == _installer_excludes()


def test_wip_code_is_left_out_of_the_packages():
    excludes = _pyproject_excludes()[0]
    for module_dir, data in _repo_modules():
        rel_dir = module_dir.relative_to(REPO).as_posix()
        if data.get("status") == "wip":
            assert _excluded(rel_dir, excludes), f"WIP module {rel_dir} is not excluded"
            continue
        assert not _excluded(rel_dir, excludes), f"released module {rel_dir} is excluded"
        for tool in data["tools"]:
            entry_file = tool["entry"].partition(":")[0].replace(".", "/") + ".py"
            if tool.get("status") == "wip":
                assert _excluded(entry_file, excludes), (
                    f"WIP tool {tool['tool_api']}: {entry_file} not excluded"
                )
            else:
                assert not _excluded(entry_file, excludes), f"released tool {tool['tool_api']} is excluded"


def _dotted(rel_path):
    return rel_path.removesuffix(".py").replace("/", ".")


def _imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def test_released_code_does_not_import_wip_code():
    excludes = _pyproject_excludes()[0]
    wip_names = {_dotted(p) for p in excludes}
    bad = []
    for path in sorted(registry.PACKAGE_DIR.rglob("*.py")):
        rel = path.relative_to(REPO).as_posix()
        if _excluded(rel, excludes) or "/docs/" in rel or "/tests/" in rel:
            continue
        for name in _imports(path):
            if any(name == w or name.startswith(w + ".") for w in wip_names):
                bad.append(f"{rel} imports {name}")
    assert bad == []


def test_excluded_paths_exist():
    for rel in _pyproject_excludes()[0]:
        assert (REPO / rel).exists(), f"{rel} is in the exclude list but not in the repo"


# --- the docs -------------------------------------------------------------------------------


def _published_pages():
    sites = [REPO / "docs" / "files"] + [d / "docs" / "files" for d, _ in _repo_modules()]
    return [p for site in sites for p in site.rglob("*.md")] + [REPO / "README.md"]
