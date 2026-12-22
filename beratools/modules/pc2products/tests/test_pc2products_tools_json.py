"""The PC2Products module's tools.json, as the frame loads it."""

import importlib
import inspect

import pytest

from beratools.core import registry

MODULE = "pc2products"

# The bt subcommands of this module's released tools; they must not change
CLI_NAMES = {
    "dtm": "rpy_dtm_by",
    "normalize": "rpy_normalized_PC",
    "chm_dsm": "rpy_CHM_DSM_by",
    "las_info": "rpy_las_info",
    "cellsize": "rpy_find_cellsize",
    "lidar_index": "rpy_lidar_index",
    "tile": "rpy_lidar_tile",
    "hh": "rpy_PC2hummock_hollow",
    "gnd_csf": "rpy_gnd_csf",
    "surface_water": "rpy_surface_water",
    "dtw": "rpy_dtw",
    "line_analysis": "rpy_seismic_line_analysis",
}


def _box():
    return next(box for box in registry.get_registry().toolbox if box["module"] == MODULE)


def test_module_loads_without_errors():
    assert [e for e in registry.get_registry().errors if e.startswith(f"{MODULE}:")] == []
    assert _box()["category"] == "PC2Products"


def test_cli_names_are_unchanged():
    # work-in-progress tools aren't published, and are checked in tests of their own
    released = [tool for tool in _box()["tools"] if tool["status"] == "released"]
    assert {tool["cli_name"]: tool["tool_api"] for tool in released} == CLI_NAMES


def _tools():
    return [pytest.param(tool, id=tool["tool_api"]) for tool in _box()["tools"]]


@pytest.mark.parametrize("tool", _tools())
def test_function_defaults_match_the_gui(tool):
    # The GUI and bt take a parameter's default from tools.json; a script calling the tool's
    # function must get the same one (rpy_gnd_csf's class_threshold was 0.3 there, 0.5 in the GUI)
    module, name = tool["entry"].split(":")
    signature = inspect.signature(getattr(importlib.import_module(module), name)).parameters
    differ = {}
    for param in tool["parameters"]:
        default = signature[param["variable"]].default
        if default is inspect.Parameter.empty or "default" not in param:
            continue
        if default != param["default"] or type(default) is bool and type(param["default"]) is not bool:
            differ[param["variable"]] = (default, param["default"])
    assert differ == {}, "function default vs tools.json default"
