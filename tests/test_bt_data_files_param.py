"""Tests for the "files" parameter type (a list of input files, shown as a MultiFileSelector)."""

import pytest

from beratools.gui.bt_data import BTData


def _files_param(optional=False):
    return {
        "variable": "in_rasters",
        "type": "files",
        "subtype": ["raster"],
        "optional": optional,
        "output": False,
    }


def test_validate_files_returns_list(tmp_path):
    bt = BTData()
    paths = []
    for name in ("a.tif", "b.tif"):
        (tmp_path / name).write_bytes(b"")
        paths.append(str(tmp_path / name))

    assert bt.validate_tool_parameter(paths, _files_param()) == paths
    # a single path, e.g. from the command line, is taken as a one-file list
    assert bt.validate_tool_parameter(paths[0], _files_param()) == paths[:1]


def test_validate_files_rejects_missing_file(tmp_path):
    bt = BTData()
    with pytest.raises(ValueError, match="File not found"):
        bt.validate_tool_parameter([str(tmp_path / "gone.tif")], _files_param())


def test_validate_files_empty_list():
    bt = BTData()
    assert bt.validate_tool_parameter([], _files_param(optional=True)) is None
    with pytest.raises(ValueError, match="at least one file"):
        bt.validate_tool_parameter([], _files_param())


def test_files_param_maps_to_file_list():
    bt = BTData()
    single_param = {}
    bt._set_param_type_for_input(single_param, {"type": "files", "subtype": ["raster"]})
    assert single_param["parameter_type"] == {"FileList": ["raster"]}
