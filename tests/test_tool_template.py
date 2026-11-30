"""The sample tool in beratools/core/tool_template.py still matches the frame and its docs page."""

import inspect
import json
import re
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point

from beratools.core import registry, tool_template
from beratools.utility.tool_args import CallMode

DOC_PAGE = Path(__file__).parents[1] / "docs" / "files" / "developer" / "tool_template.md"


def _sample_module():
    """The sample tools.json shown on the docs page."""
    block = re.search(r"```json\n(.*?)\n```", DOC_PAGE.read_text(encoding="utf-8"), re.DOTALL)
    return json.loads(block.group(1))


def test_sample_tools_json_on_the_docs_page_is_valid():
    assert registry._schema_errors(_sample_module()) == []


def test_function_takes_the_sample_parameters_and_frame_args():
    params = inspect.signature(tool_template.tool_template).parameters
    tool = _sample_module()["tools"][0]
    for p in tool["parameters"]:
        assert p["variable"] in params
    for frame_arg in ("processes", "call_mode", "log_level"):
        assert frame_arg in params
    # the name passed to compose_tool_kwargs must be the tool_api
    assert f'compose_tool_kwargs("{tool["tool_api"]}")' in inspect.getsource(tool_template)


def test_template_buffers_each_feature(tmp_path):
    src = tmp_path / "in.gpkg"
    gpd.GeoDataFrame(geometry=[Point(0, 0), Point(100, 0)], crs="EPSG:3400").to_file(src, layer="pts")
    out = tmp_path / "out.gpkg"
    tool_template.tool_template(
        f"{src}|pts", 10, f"{out}|buf", processes=1, call_mode=CallMode.CLI
    )
    result = gpd.read_file(out, layer="buf")
    assert len(result) == 2
    assert all(abs(a - 314.0) < 2 for a in result.area)  # pi * 10^2, polygonised