"""The bt subcommands of the Raster2Products tools: how their values are parsed and checked."""

import pytest

from beratools.cli import entry


@pytest.fixture
def fake_tool(monkeypatch):
    """Replace tool dispatch with a recorder; return the kwargs it received."""
    received = {}

    def _fake_tool(**kwargs):
        received.update(kwargs)

    monkeypatch.setattr("beratools.utility.env_checks.configure_gdal_proj_environment", lambda: None)
    monkeypatch.setattr("beratools.utility.env_checks.warn_gdal_proj_env", lambda: None)
    monkeypatch.setattr(entry, "_resolve_tool_function", lambda _api: _fake_tool)
    return received


def test_ndtm_fr_dtmraster_converts_numbers_and_checks_smoothing(fake_tool):
    code = entry.run(
        argv=["ndtm_fr_dtmraster", "--in_dtm", "dtm.tif", "--out_folder", "out", "--Smooth_by", "median",
              "--Min_ws", "4.5", "--tile_size", "1000"],
        prog_name="bt",
    )

    assert code == 0
    assert fake_tool["Smooth_by"] == "median"
    assert fake_tool["Min_ws"] == pytest.approx(4.5)
    assert fake_tool["tile_size"] == 1000 and type(fake_tool["tile_size"]) is int
    assert fake_tool["merge_output"] is False  # optional, false by default
    assert fake_tool["skip_existing"] is False

    entry.run(
        argv=[
            "ndtm_fr_dtmraster",
            "--in_dtm",
            "dtm_tiles",
            "--out_folder",
            "out",
            "--Smooth_by",
            "mean",
            "--Min_ws",
            "3",
            "--merge_output",
            "true",
            "--skip_existing",
            "true",
        ],
        prog_name="bt",
    )
    assert fake_tool["merge_output"] is True and fake_tool["skip_existing"] is True

    with pytest.raises(SystemExit):
        entry.run(
            argv=["ndtm_fr_dtmraster", "--in_dtm", "dtm.tif", "--out_folder", "out", "--Smooth_by", "max"],
            prog_name="bt",
        )


def test_chm_fr_dsm_dtm_takes_files_or_folders(fake_tool):
    code = entry.run(
        argv=["chm_fr_dsm_dtm", "--in_dsm", "dsm_tiles", "--in_dtm", "dtm.tif", "--out_folder", "out",
              "--tile_size", "500"],
        prog_name="bt",
    )

    assert code == 0
    assert fake_tool["in_dsm"] == "dsm_tiles" and fake_tool["in_dtm"] == "dtm.tif"
    assert fake_tool["tile_size"] == 500 and type(fake_tool["tile_size"]) is int
    assert fake_tool["skip_existing"] is False  # optional, false by default
