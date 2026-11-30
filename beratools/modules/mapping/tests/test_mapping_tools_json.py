"""The Mapping module's tools.json, as the frame loads it."""

from beratools.core import registry

MODULE = "mapping"

# The bt subcommands of this module's tools; they must not change
CLI_NAMES = {
    "check_line": "check_seed_line",
    "vertex_opt": "vertex_optimization",
    "centerline": "centerline",
    "smooth_line": "smooth_centerline",
    "footprint_abs": "canopy_footprint_absolute",
    "footprint_rel": "line_footprint_relative",
    "footprint_grd": "ground_footprint",
    "footprint_plots": "footprint_plots",
}


def _box():
    return next(box for box in registry.get_registry().toolbox if box["module"] == MODULE)


def test_module_loads_without_errors():
    assert [e for e in registry.get_registry().errors if e.startswith(f"{MODULE}:")] == []
    assert _box()["category"] == "Mapping"


def test_cli_names_are_unchanged():
    assert {tool["cli_name"]: tool["tool_api"] for tool in _box()["tools"]} == CLI_NAMES


def test_no_tool_is_wip():
    assert all(tool["status"] == "released" for tool in _box()["tools"])
