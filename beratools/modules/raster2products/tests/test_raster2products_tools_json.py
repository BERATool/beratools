"""The Raster2Products module's tools.json, as the frame loads it."""

from beratools.core import registry

MODULE = "raster2products"

# The bt subcommands of this module's tools; they must not change
CLI_NAMES = {
    "ndtm_fr_dtmraster": "ndtm_fr_dtmraster",
    "chm_fr_dsm_dtm": "chm_fr_dsm_dtm",
}


def _box():
    return next(box for box in registry.get_registry().toolbox if box["module"] == MODULE)


def test_module_loads_without_errors():
    assert [e for e in registry.get_registry().errors if e.startswith(f"{MODULE}:")] == []
    assert _box()["category"] == "Raster2Products"


def test_cli_names_are_unchanged():
    assert {tool["cli_name"]: tool["tool_api"] for tool in _box()["tools"]} == CLI_NAMES


def test_no_tool_is_wip():
    assert all(tool["status"] == "released" for tool in _box()["tools"])
