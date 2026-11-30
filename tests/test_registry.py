"""The tool registry: loading, checking and merging the modules' tools.json files."""

import copy
import importlib.util
import json

import pytest

import beratools
from beratools.core import registry

PARAM = {
    "variable": "in_file",
    "label": "Input file",
    "description": "",
    "type": "file",
    "subtype": "vector",
    "default": "",
    "output": False,
    "optional": False,
}


def _module(name, tools=None):
    return {
        "module": name,
        "version": "0.1.0",
        "requires_frame": ">=0.7",
        "category": name.title(),
        "description": "",
        "tools": tools if tools is not None else [_tool(name)],
    }


def _tool(name, params=None):
    return {
        "name": f"{name} tool",
        "info": "",
        "tool_api": f"{name}_tool",
        "cli_name": f"{name}_cmd",
        "entry": f"{name}.tool:run",
        "tech_link": "",
        "parameters": params if params is not None else [copy.deepcopy(PARAM)],
    }


def _write(tmp_path, data):
    name = data["module"] if isinstance(data, dict) else "broken"
    path = tmp_path / name / "tools.json"
    path.parent.mkdir()
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


# --- the modules in this repo -------------------------------------------------------------


# Every tool of the installed modules; each module's tests check its own tools and bt subcommands
ALL_TOOLS = sorted(registry.get_registry().by_api())


def test_real_modules_load_without_errors():
    reg = registry.load_registry()
    assert reg.errors == []
    assert reg.toolbox
    assert all(box["tools"] for box in reg.toolbox)


@pytest.mark.parametrize("tool_api", ALL_TOOLS)
def test_entry_points_at_an_existing_function_and_script(tool_api):
    module_name, _, func_name = registry.get_registry().tool(tool_api)["entry"].partition(":")
    spec = importlib.util.find_spec(module_name)
    assert spec is not None
    assert func_name in spec.loader.get_source(module_name)
    assert registry.tool_script(tool_api).name == f"{tool_api}.py"


def test_as_dict_is_a_copy():
    reg = registry.get_registry()
    data = reg.as_dict()
    data["toolbox"][0]["tools"].clear()
    assert reg.toolbox[0]["tools"]


def test_unknown_tool_api():
    with pytest.raises(ValueError, match="Unsupported tool_api"):
        registry.get_registry().tool("no_such_tool")


@pytest.mark.parametrize("tool_api", ALL_TOOLS)
def test_tech_link_is_a_page_of_its_modules_docs(tool_api):
    reg = registry.get_registry()
    box = next(b for b in reg.toolbox if any(t["tool_api"] == tool_api for t in b["tools"]))
    module_dir = registry.PACKAGE_DIR / "modules" / box["module"]
    data = json.loads((module_dir / "tools.json").read_text(encoding="utf-8"))
    link = reg.tool(tool_api)["tech_link"]
    assert link.startswith(data["docs_url"])
    page = link[len(data["docs_url"]) :].rstrip("/") + ".md"
    if (module_dir / "docs" / "files" / page).is_file():
        return
    # a WIP tool's page waits in docs/wip, outside the published site, until the tool is released
    assert reg.tool(tool_api)["status"] == "wip"
    assert (module_dir / "docs" / "wip" / page.split("/")[-1]).is_file()


# Every module's tools.json, work-in-progress ones included
MODULE_FILES = registry.module_files()


@pytest.mark.parametrize("path", MODULE_FILES, ids=lambda p: p.parent.name)
def test_module_version_is_the_frame_version(path):
    # the modules are released with the frame, in one package: when bumping beratools.__version__ for a
    # release, set every module's "version" to it too
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == beratools.__version__

# --- checks on module files ---------------------------------------------------------------


def test_good_module_loads_with_defaults(tmp_path):
    reg = registry.load_registry([_write(tmp_path, _module("alpha"))])
    assert reg.errors == []
    assert reg.toolbox[0]["module"] == "alpha"
    assert reg.tool("alpha_tool")["tool_type"] == "python"


def test_relative_tech_link_resolves_against_docs_url(tmp_path):
    module = _module("alpha", tools=[_tool("alpha"), _tool("beta")])
    module["docs_url"] = "https://example.org/alpha/"
    module["tools"][0]["tech_link"] = "user/alpha/"
    module["tools"][1]["tech_link"] = "https://elsewhere.org/beta/"
    reg = registry.load_registry([_write(tmp_path, module)])
    assert reg.errors == []
    assert reg.tool("alpha_tool")["tech_link"] == "https://example.org/alpha/user/alpha/"
    assert reg.tool("beta_tool")["tech_link"] == "https://elsewhere.org/beta/"


def test_docs_url_must_end_in_a_slash(tmp_path):
    module = _module("alpha")
    module["docs_url"] = "https://example.org/alpha"
    reg = registry.load_registry([_write(tmp_path, module)])
    assert reg.toolbox == []
    assert "docs_url" in reg.errors[0]


def test_unreadable_file_is_skipped(tmp_path):
    good = _write(tmp_path, _module("alpha"))
    bad = _write(tmp_path, "{ not json")
    reg = registry.load_registry([bad, good])
    assert [box["module"] for box in reg.toolbox] == ["alpha"]
    assert reg.errors[0].startswith("broken: cannot read")


def test_misspelled_key_is_rejected(tmp_path):
    pytest.importorskip("jsonschema")
    data = _module("alpha")
    data["tools"][0]["parameters"][0]["unti"] = "m"
    reg = registry.load_registry([_write(tmp_path, data)])
    assert reg.toolbox == []
    assert "'unti' was unexpected" in reg.errors[0]
    assert "tools[0].parameters[0]" in reg.errors[0]


def test_wrong_value_is_rejected(tmp_path):
    pytest.importorskip("jsonschema")
    data = _module("alpha")
    data["tools"][0]["parameters"][0]["type"] = "nmber"
    reg = registry.load_registry([_write(tmp_path, data)])
    assert reg.toolbox == []
    assert "'nmber' is not one of" in reg.errors[0]


def test_missing_key_is_rejected_without_jsonschema(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "_schema_validator", lambda: None)
    data = _module("alpha")
    del data["tools"][0]["entry"]
    reg = registry.load_registry([_write(tmp_path, data)])
    assert reg.toolbox == []
    assert reg.errors == ["alpha: tools[0]: 'entry' is a required property"]


def test_duplicate_variable_is_rejected(tmp_path):
    data = _module("alpha", [_tool("alpha", [copy.deepcopy(PARAM), copy.deepcopy(PARAM)])])
    reg = registry.load_registry([_write(tmp_path, data)])
    assert reg.toolbox == []
    assert "variable 'in_file' is used more than once" in reg.errors[0]


@pytest.mark.parametrize(
    "link",
    [
        {"depends_on": {"variable": "no_such", "condition": True}},
        {
            "depends_on": {
                "conditions": [
                    {"variable": "in_file", "condition": 1},
                    {"variable": "no_such", "condition": 2},
                ]
            }
        },
        {"field_of": "no_such", "type": "text", "subtype": "field"},
    ],
)
def test_link_to_unknown_variable_is_rejected(tmp_path, link):
    second = {**copy.deepcopy(PARAM), "variable": "second", **link}
    data = _module("alpha", [_tool("alpha", [copy.deepcopy(PARAM), second])])
    reg = registry.load_registry([_write(tmp_path, data)])
    assert reg.toolbox == []
    assert "'no_such' is not a variable of this tool" in reg.errors[0]


@pytest.mark.parametrize("key", registry.UNIQUE_TOOL_KEYS)
def test_clash_with_earlier_module_skips_the_later_one(tmp_path, key):
    first = _module("alpha")
    second = _module("beta")
    second["tools"][0][key] = first["tools"][0][key]
    reg = registry.load_registry([_write(tmp_path, first), _write(tmp_path, second)])
    assert [box["module"] for box in reg.toolbox] == ["alpha"]
    assert f"{key} '{first['tools'][0][key]}' is already used by module 'alpha'" in reg.errors[0]


@pytest.mark.parametrize("frame_version", ["0.7.0", "0.7.3", "0.8.0.dev2"])
def test_module_loads_on_a_frame_it_accepts(tmp_path, frame_version):
    reg = registry.load_registry([_write(tmp_path, _module("alpha"))], frame_version=frame_version)
    assert reg.errors == []
    assert [box["module"] for box in reg.toolbox] == ["alpha"]


@pytest.mark.parametrize(
    ("spec", "frame_version"), [(">=0.8", "0.7.0"), (">=0.7,<0.8", "0.8.0"), ("==0.6", "0.7.0")]
)
def test_module_for_another_frame_is_skipped(tmp_path, spec, frame_version):
    module = _module("alpha")
    module["requires_frame"] = spec
    reg = registry.load_registry([_write(tmp_path, module)], frame_version=frame_version)
    assert reg.toolbox == []
    assert reg.errors == [f"alpha: needs frame {spec}, this frame is {frame_version}"]


def test_unreadable_frame_range_is_rejected_without_jsonschema(tmp_path, monkeypatch):
    # the schema rejects it first; without jsonschema the registry still does
    monkeypatch.setattr(registry, "_schema_validator", lambda: None)
    module = _module("alpha")
    module["requires_frame"] = "seven"
    reg = registry.load_registry([_write(tmp_path, module)])
    assert reg.toolbox == []
    assert "requires_frame 'seven' is not a version range" in reg.errors[0]


def test_clash_inside_one_module(tmp_path):
    tool = _tool("alpha")
    other = {**_tool("alpha"), "name": "Other", "tool_api": "other"}
    reg = registry.load_registry([_write(tmp_path, _module("alpha", [tool, other]))])
    assert reg.toolbox == []
    assert "cli_name 'alpha_cmd' is used more than once in this module" in reg.errors[0]
