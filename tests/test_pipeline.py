"""
Tests for user-built pipelines (beratools.core.pipeline).

They run on the made-up tools in data/demo_module/tools.json, so they need no real module; the
pipelines of real tools are tested in test_cross_module.py.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

from beratools.core import pipeline, registry

DEMO = Path(__file__).parent / "data" / "demo_module" / "tools.json"


@pytest.fixture(autouse=True)
def demo_tools(monkeypatch):
    """Give the pipeline the demo module's tools instead of the installed modules'."""
    reg = registry.load_registry([DEMO])
    assert reg.errors == []
    monkeypatch.setattr(pipeline, "get_registry", lambda: reg)
    monkeypatch.setattr(pipeline, "tool_script", lambda tool_api: Path("demo", f"{tool_api}.py"))
    pipeline._tool_params.cache_clear()
    yield reg
    pipeline._tool_params.cache_clear()


def _steps(tmp_path=None):
    rasters = (tmp_path / "rasters").as_posix() if tmp_path else "rasters"
    points = pipeline.new_step("demo_points", {"in_las_folder": "las", "out_folder": "classified"})
    grid = pipeline.new_step(
        "demo_grid", {"in_las_folder": "", "out_folder": rasters}, links={"in_las_folder": points["id"]}
    )
    return [points, grid]


def test_link_kinds_come_from_tools_json():
    assert pipeline.linkable_inputs("demo_grid") == {"in_las_folder": "pts"}
    assert pipeline.linkable_inputs("demo_use") == {"in_grid": "grid", "in_mark": "mark"}
    assert pipeline.produced_kinds("demo_points") == {"pts": ("out_folder", [])}
    assert set(pipeline.produced_kinds("demo_grid")) == {"grid", "slope"}
    assert pipeline.produced_kinds("demo_info") == {}


def test_folder_link_resolves_to_output_folder():
    steps = _steps()
    assert pipeline.resolve_step_args(steps, 1) == {"in_las_folder": "classified", "out_folder": "rasters"}
    # resolving doesn't change the stored step
    assert steps[1]["args"]["in_las_folder"] == ""


def test_file_link_picks_first_matching_pattern_newest_first(tmp_path):
    points, grid = _steps(tmp_path)
    use = pipeline.new_step("demo_use", {"out_folder": "use_out"}, links={"in_grid": grid["id"]})
    steps = [points, grid, use]

    with pytest.raises(FileNotFoundError, match="Step 2 wrote no file matching"):
        pipeline.resolve_step_args(steps, 2)

    rasters = tmp_path / "rasters"
    rasters.mkdir()
    (rasters / "tile_TIN_GRID.tif").write_text("")
    (rasters / "Merged_TIN_SLOPE.tif").write_text("")
    assert pipeline.resolve_step_args(steps, 2)["in_grid"] == (rasters / "tile_TIN_GRID.tif").as_posix()

    old, new = rasters / "Merged_TIN_GRID.tif", rasters / "Merged_K_GRID.tif"
    old.write_text("")
    new.write_text("")
    os.utime(old, (1, 1))
    assert pipeline.resolve_step_args(steps, 2)["in_grid"] == new.as_posix()

    assert pipeline.describe_link(steps, use, "in_grid") == f"{rasters.as_posix()}/Merged_*_GRID.tif"


def test_default_links_pick_latest_matching_step():
    points = pipeline.new_step("demo_points")
    grid = pipeline.new_step("demo_grid")
    filtered = pipeline.new_step("demo_filter")
    mark = pipeline.new_step("demo_mark")
    assert pipeline.default_links([points, grid], "demo_grid") == {"in_las_folder": points["id"]}
    assert pipeline.default_links([points, filtered, grid], "demo_grid") == {"in_las_folder": filtered["id"]}
    assert pipeline.default_links([grid], "demo_info") == {}
    assert pipeline.default_links([points, grid, mark], "demo_use") == {
        "in_grid": grid["id"], "in_mark": mark["id"]
    }


def test_relink_follows_step_order():
    points = pipeline.new_step("demo_points")
    grid = pipeline.new_step("demo_grid", links={"in_las_folder": points["id"]})
    filtered = pipeline.new_step("demo_filter")
    pipeline.relink([points, filtered, grid])
    assert points["links"] == {}
    assert filtered["links"] == {"in_las_folder": points["id"]}
    assert grid["links"] == {"in_las_folder": filtered["id"]}

    pipeline.relink([grid, points, filtered])
    assert grid["links"] == {}
    assert filtered["links"] == {"in_las_folder": points["id"]}


def test_validate_pipeline_reports_bad_links():
    assert pipeline.validate_pipeline([]) == ["The pipeline has no steps."]
    assert pipeline.validate_pipeline(_steps()) == []

    points, grid = _steps()
    assert "runs after it" in pipeline.validate_pipeline([grid, points])[0]
    assert "no longer exists" in pipeline.validate_pipeline([grid])[0]

    points["args"]["out_folder"] = ""
    assert "no 'out_folder' set" in pipeline.validate_pipeline([points, grid])[0]

    points, grid = _steps()
    grid["links"] = {"out_folder": points["id"]}
    assert "can't be linked" in pipeline.validate_pipeline([points, grid])[0]

    use = pipeline.new_step("demo_use", links={"in_grid": points["id"]})
    assert "doesn't produce the grid" in pipeline.validate_pipeline([points, use])[0]


def test_save_and_load_round_trip(tmp_path):
    steps = _steps()
    path = tmp_path / "my_pipeline.json"
    pipeline.save_pipeline(path, steps)

    assert json.loads(path.read_text())["format"] == pipeline.PIPELINE_FORMAT
    assert pipeline.load_pipeline(path) == steps


def test_load_converts_format_1_links(tmp_path):
    path = tmp_path / "old.json"
    old_steps = [
        {"id": "a", "tool_api": "demo_points", "args": {}, "input_from": None},
        {"id": "b", "tool_api": "demo_grid", "args": {}, "input_from": "a"},
    ]
    path.write_text(json.dumps({"format": 1, "steps": old_steps}))
    steps = pipeline.load_pipeline(path)
    assert [s["links"] for s in steps] == [{}, {"in_las_folder": "a"}]


def test_load_rejects_unknown_format(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"format": 99, "steps": []}))
    with pytest.raises(ValueError, match="Unsupported pipeline format"):
        pipeline.load_pipeline(path)


def test_tool_command_stringifies_args():
    cmd = pipeline.tool_command("demo_grid", {"in_las_folder": "las", "cell_size": 0.5}, 4)
    assert cmd[0] == "demo/demo_grid.py"
    assert json.loads(cmd[2]) == {"in_las_folder": "las", "cell_size": "0.5"}
    assert cmd[3:] == ["-p", "4", "-c", "CLI", "-l", "INFO"]


def test_missing_inputs_skips_linked_and_output_paths(tmp_path):
    points, grid = _steps()
    assert pipeline.missing_inputs([points, grid]) == ["Step 1: Input point folder not found: las"]

    points["args"]["in_las_folder"] = tmp_path.as_posix()
    assert pipeline.missing_inputs([points, grid]) == []

    use = pipeline.new_step("demo_use", {"in_segments": f"{(tmp_path / 'gone.gpkg').as_posix()}|segments"})
    assert pipeline.missing_inputs([use]) == [
        f"Step 1: Segment polygons not found: {(tmp_path / 'gone.gpkg').as_posix()}"
    ]


def test_run_pipeline_refuses_missing_inputs(monkeypatch):
    monkeypatch.setattr(pipeline.subprocess, "run", lambda *a, **k: pytest.fail("a step was run"))
    with pytest.raises(ValueError, match="not found: las"):
        pipeline.run_pipeline(_steps())


def test_run_pipeline_runs_steps_in_order_and_stops_on_failure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "las").mkdir()
    calls = []

    def fake_run(cmd, env=None):
        # unbuffered and in UTF-8 mode; see pipeline.TOOL_PYTHON_OPTIONS
        assert cmd[1:4] == ["-u", "-X", "utf8"]
        calls.append((cmd[4], json.loads(cmd[6])))
        return subprocess.CompletedProcess(cmd, 0 if len(calls) == 1 else 1)

    monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
    steps = _steps() + [pipeline.new_step("demo_info", {"in_las_folder": "las"})]

    with pytest.raises(RuntimeError, match="Step 2"):
        pipeline.run_pipeline(steps)

    assert [c[0].rsplit("/", 1)[1] for c in calls] == ["demo_points.py", "demo_grid.py"]
    assert calls[1][1]["in_las_folder"] == "classified"
