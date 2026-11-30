"""
Pipeline panel tests using pytest-qt.

Tests dragging tools into the pipeline, linking, reordering, editing a step in the tool form,
saving/loading, and running the steps one after another. They use the Mapping tools, which come
with the frame; the tests of folder and raster file links need the PC2Products tools and are
skipped without them.
"""

from unittest.mock import MagicMock, patch

import pytest
from frame_test_utils import requires_tools
from PyQt5 import QtCore, QtWidgets

from beratools.gui.pipeline_panel import tool_name_from_mime

pytestmark = pytest.mark.gui_qt

# Mapping tools: each reads a line, and all but the footprint tools write one
SEED = "Check Seed Lines"
CENTER = "Centerline"
SMOOTH = "Smooth Centerline"
FOOT = "Canopy Footprint (Absolute Threshold)"
GROUND = "Ground Footprint"

# PC2Products tools, for the folder and raster file links
CSF = "Ground Classify Using CSF"
DTM = "Generate DTM from LiDAR Data"
HH = "Detect Hummock and Hollow from LiDAR Data"
SEISMIC = "Seismic Line Disturbance Analysis"
needs_pc2products = requires_tools(
    "rpy_gnd_csf", "rpy_dtm_by", "rpy_PC2hummock_hollow", "rpy_seismic_line_analysis", "rpy_dtw"
)


@pytest.fixture
def panel(main_window):
    main_window.left_tabs.setCurrentWidget(main_window.pipeline_panel)
    return main_window.pipeline_panel


def _labels(panel):
    return [panel.list_widget.item(i).text() for i in range(panel.list_widget.count())]


def test_tool_tree_drag_carries_tool_name(main_window):
    tree = main_window.tree_view
    index = tree.tags_model.mapFromSource(tree.get_tool_index(CENTER))
    mime = tree.tags_model.mimeData([index])
    assert tool_name_from_mime(mime) == CENTER


def test_added_tool_links_to_latest_line(panel):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.add_tool(FOOT)

    assert _labels(panel) == [f"1. {SEED}", f"2. {CENTER}   \u2190 step 1", f"3. {FOOT}   \u2190 step 2"]
    assert panel.steps[1]["links"] == {"in_line": panel.steps[0]["id"]}


def test_inputs_link_to_matching_steps(panel):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.add_tool(FOOT)
    panel.add_tool(GROUND)

    seed, center, foot, ground = panel.steps
    assert ground["links"] == {"in_line": center["id"], "in_footprint": foot["id"]}
    assert _labels(panel)[3] == f"4. {GROUND}   \u2190 steps 2, 3"
    # only steps that produce a footprint are offered for in_footprint
    combo = panel.link_combos["in_footprint"]
    assert [combo.itemData(i) for i in range(combo.count())] == [None, foot["id"]]
    assert set(panel.link_combos) == {"in_line", "in_footprint"}


def test_category_drop_is_ignored(panel):
    panel.add_tool("Mapping")
    assert panel.steps == []


def test_move_and_remove_steps(panel):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.add_tool(FOOT)

    panel.move_step(2, 0)
    assert [s["tool_api"] for s in panel.steps] == [
        "canopy_footprint_absolute", "check_seed_line", "centerline"
    ]

    panel.list_widget.setCurrentRow(1)
    panel.remove_step()
    assert [s["tool_api"] for s in panel.steps] == ["canopy_footprint_absolute", "centerline"]
    # links to the removed step are dropped, and a footprint isn't a line
    assert all(s["links"] == {} for s in panel.steps)


def test_remove_relinks_to_earlier_step(panel):
    panel.add_tool(SEED)
    panel.add_tool(SMOOTH)
    panel.add_tool(CENTER)
    assert panel.steps[2]["links"] == {"in_line": panel.steps[1]["id"]}

    panel.list_widget.setCurrentRow(1)
    panel.remove_step()
    assert panel.steps[1]["links"] == {"in_line": panel.steps[0]["id"]}


def test_insert_and_move_relink_steps(panel):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.add_tool(FOOT, row=1)  # doesn't write a line, so Centerline still reads the seed lines
    seed, foot, center = panel.steps
    assert center["links"] == {"in_line": seed["id"]}

    panel.add_tool(SMOOTH, row=1)  # the others now read the smoothed lines
    smooth = panel.steps[1]
    assert smooth["links"] == {"in_line": seed["id"]}
    assert foot["links"] == center["links"] == {"in_line": smooth["id"]}

    panel.move_step(1, 4)  # smoothing last: the others read the seed lines again
    assert [s["tool_api"] for s in panel.steps] == [
        "check_seed_line",
        "canopy_footprint_absolute",
        "centerline",
        "smooth_centerline",
    ]
    assert foot["links"] == center["links"] == {"in_line": seed["id"]}
    assert smooth["links"] == {"in_line": center["id"]}


def test_link_combo_unlinks_step(panel, qtbot):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)

    combo = panel.link_combos["in_line"]
    assert combo.currentData() == panel.steps[0]["id"]
    panel.link_changed("in_line", combo.findData(None))
    assert panel.steps[1]["links"] == {}
    qtbot.waitUntil(lambda: _labels(panel)[1] == f"2. {CENTER}")


def test_selected_step_edits_are_stored(main_window, panel):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.steps[0]["args"]["out_line"] = "D:/lines.gpkg|seed_lines_checked"
    panel.list_widget.setCurrentRow(0)
    panel.list_widget.setCurrentRow(1)

    assert main_window.pipeline_step is panel.steps[1]
    assert main_window.btn_layout_top.itemAt(0).widget().text() == f"Step 2: {CENTER}"
    in_widget = main_window.tool_widget.widgets_by_variable["in_line"]
    assert not in_widget.isEnabled()
    assert in_widget.in_file.placeholderText() == "D:/lines.gpkg|seed_lines_checked"

    main_window.tool_widget.widgets_by_variable["in_raster"].in_file.setText("D:/chm.tif")
    assert panel.steps[1]["args"]["in_raster"] == "D:/chm.tif"

    # choosing a tool from the tree stops editing the step
    main_window.set_tool(FOOT)
    assert main_window.pipeline_step is None
    assert panel.steps[1]["args"]["in_raster"] == "D:/chm.tif"


def test_clicking_selected_tool_leaves_step(main_window, panel):
    main_window.set_tool(FOOT)
    panel.add_tool(SEED)
    assert main_window.pipeline_step is panel.steps[0]

    # the tool is still selected in the tree, so only the click tells the window to show it
    tree = main_window.tree_view
    tree.tree_item_clicked(tree.tags_model.mapFromSource(tree.get_tool_index(FOOT)))
    assert main_window.pipeline_step is None
    assert main_window.btn_layout_top.itemAt(0).widget().text() == FOOT


def test_clicking_history_tool_leaves_step(main_window, panel):
    main_window.set_tool(FOOT)
    panel.add_tool(SEED)
    assert main_window.pipeline_step is panel.steps[0]

    history = main_window.tool_history
    history.set_data_list([FOOT])
    history.item_clicked(history.list_model.index(0, 0))
    assert main_window.pipeline_step is None
    assert main_window.btn_layout_top.itemAt(0).widget().text() == FOOT


def test_tool_values_kept_while_editing_steps(main_window, panel):
    main_window.set_tool(CENTER)
    main_window.tool_widget.widgets_by_variable["in_raster"].in_file.setText("D:/my_chm.tif")
    panel.add_tool(SEED)
    main_window.tool_widget.widgets_by_variable["in_raster"].in_file.setText("D:/step_chm.tif")

    main_window.set_tool(CENTER)
    assert main_window.tool_widget.widgets_by_variable["in_raster"].in_file.text() == "D:/my_chm.tif"
    assert panel.steps[0]["args"]["in_raster"] == "D:/step_chm.tif"


def test_switching_tabs_switches_between_tool_and_step(main_window, panel):
    main_window.set_tool(FOOT)
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.list_widget.setCurrentRow(0)

    main_window.left_tabs.setCurrentWidget(main_window.tool_history)
    assert main_window.pipeline_step is None
    assert main_window.btn_layout_top.itemAt(0).widget().text() == FOOT

    main_window.left_tabs.setCurrentWidget(panel)
    assert main_window.pipeline_step is panel.steps[0]
    assert main_window.btn_layout_top.itemAt(0).widget().text() == f"Step 1: {SEED}"


def test_removing_last_step_shows_tool_again(main_window, panel):
    main_window.set_tool(FOOT)
    panel.add_tool(SEED)
    panel.remove_step()
    assert main_window.pipeline_step is None
    assert main_window.btn_layout_top.itemAt(0).widget().text() == FOOT


@needs_pc2products
def test_linked_raster_input_shows_file_pattern(main_window, panel):
    panel.add_tool(CSF)
    panel.add_tool(DTM)
    panel.add_tool(HH)
    panel.add_tool(SEISMIC)
    panel.steps[1]["args"]["out_folder"] = "D:/rasters"
    panel.list_widget.setCurrentRow(0)
    panel.list_widget.setCurrentRow(3)

    dtm_widget = main_window.tool_widget.widgets_by_variable["in_dtm"]
    assert not dtm_widget.isEnabled()
    assert dtm_widget.in_file.placeholderText() == "D:/rasters/Merged_*_DTM.tif"
    assert main_window.tool_widget.widgets_by_variable["in_dtw"].isEnabled()


def test_save_and_load(panel, tmp_path):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    path = (tmp_path / "p.json").as_posix()

    with patch("PyQt5.QtWidgets.QFileDialog.getSaveFileName", return_value=(path, "")):
        panel.save()
    saved = [dict(s) for s in panel.steps]

    panel.steps = []
    with patch("PyQt5.QtWidgets.QFileDialog.getOpenFileName", return_value=(path, "")):
        panel.load()
    assert panel.steps == saved
    assert panel.list_widget.currentRow() == 0


def test_clear_asks_first(panel):
    panel.add_tool(SEED)
    no = QtWidgets.QMessageBox.StandardButton.No
    with patch("PyQt5.QtWidgets.QMessageBox.question", return_value=no):
        panel.clear_steps()
    assert len(panel.steps) == 1

    yes = QtWidgets.QMessageBox.StandardButton.Yes
    with patch("PyQt5.QtWidgets.QMessageBox.question", return_value=yes):
        panel.clear_steps()
    assert panel.steps == []


def test_invalid_pipeline_is_not_run(main_window, panel):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.steps[0]["args"]["out_line"] = ""

    with patch("PyQt5.QtWidgets.QMessageBox.warning") as mock_warning, \
            patch.object(main_window, "_launch_tool") as mock_launch:
        main_window.run_pipeline()
    assert "no 'out_line' set" in mock_warning.call_args[0][2]
    mock_launch.assert_not_called()


def test_pipeline_with_missing_input_is_not_run(main_window, panel, tmp_path):
    panel.add_tool(SEED)
    missing = (tmp_path / "gone.gpkg").as_posix()
    panel.steps[0]["args"].update(in_line=f"{missing}|seed_lines", out_line="D:/lines.gpkg|checked")

    with patch("PyQt5.QtWidgets.QMessageBox.warning") as mock_warning, \
            patch.object(main_window, "_launch_tool") as mock_launch:
        main_window.run_pipeline()
    assert f"Step 1: Seed Line not found: {missing}" in mock_warning.call_args[0][2]
    mock_launch.assert_not_called()


def _finish(main_window, exit_code):
    process = MagicMock()
    process.readAllStandardOutput.return_value = b""
    process.readAllStandardError.return_value = b""
    process.exitStatus.return_value = QtCore.QProcess.NormalExit
    process.exitCode.return_value = exit_code
    main_window.process = process
    main_window.process_finished()


def test_pipeline_runs_steps_in_order(main_window, panel, qtbot, tmp_path):
    seeds = tmp_path / "seeds.gpkg"
    seeds.write_text("")
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.steps[0]["args"].update(in_line=f"{seeds.as_posix()}|seed_lines", out_line="D:/lines.gpkg|checked")
    panel.steps[1]["args"]["out_line"] = "D:/lines.gpkg|centerline"

    with patch.object(main_window, "_launch_tool") as mock_launch:
        main_window.run_pipeline()
        assert mock_launch.call_count == 1
        assert mock_launch.call_args[0][1] == "check_seed_line"
        assert not panel.btn_run.isEnabled()

        _finish(main_window, 0)
        qtbot.waitUntil(lambda: mock_launch.call_count == 2, timeout=2000)
        assert mock_launch.call_args[0][1] == "centerline"
        assert mock_launch.call_args[0][2]["in_line"] == "D:/lines.gpkg|checked"

        _finish(main_window, 0)

    assert main_window.pipeline_run is None
    assert panel.btn_run.isEnabled()
    assert "Pipeline completed." in main_window.text_edit.toPlainText()


def test_pipeline_stops_when_a_step_fails(main_window, panel):
    panel.add_tool(SEED)
    panel.add_tool(CENTER)
    panel.steps[0]["args"]["out_line"] = "D:/lines.gpkg|checked"

    with patch.object(main_window, "_launch_tool") as mock_launch:
        main_window.run_pipeline()
        _finish(main_window, 1)

    assert mock_launch.call_count == 1
    assert main_window.pipeline_run is None
    assert "Pipeline stopped: step 1 failed." in main_window.text_edit.toPlainText()


@needs_pc2products
def test_pipeline_stops_when_linked_file_is_missing(main_window, panel, qtbot, tmp_path):
    panel.add_tool(DTM)
    panel.add_tool("Depth-to-Water from Surface Water")
    panel.steps[0]["args"].update(
        in_las_folder=tmp_path.as_posix(), out_folder=(tmp_path / "empty").as_posix()
    )

    with patch.object(main_window, "_launch_tool") as mock_launch:
        main_window.run_pipeline()
        _finish(main_window, 0)
        qtbot.waitUntil(lambda: main_window.pipeline_run is None, timeout=2000)

    assert mock_launch.call_count == 1
    assert (
        "Pipeline stopped before step 2: Step 1 wrote no file matching" in main_window.text_edit.toPlainText()
    )
