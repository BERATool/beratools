"""Tests that need more than one module, such as a pipeline that runs tools of two modules."""


from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

import beratools.modules.raster2products.algo_raster_smoothing as smoothing
from beratools.core import pipeline
from beratools.utility.spatial_common import circle_kernel


def _read(path):
    with rasterio.open(path) as src:
        return src.read(1, masked=True).filled(np.nan), src.transform, src.crs


@pytest.mark.parametrize("smooth_by", ["mean", "median"])
def test_r_smooth_raster_matches_python(tmp_path, smooth_by):
    """
    smooth_raster in R (the hummock/hollow tool's) and in Python (algo_raster_smoothing) smooth alike, on
    cells that aren't square and with gaps and a ragged edge.
    """
    pytest.importorskip("rpy2")
    from beratools.modules.pc2products.r_interface import configure_r_environment

    configure_r_environment()
    import beratools.modules.pc2products.r_common as r_common

    r_common.initialize_r()
    rng = np.random.default_rng(2)
    dtm = rng.normal(500, 1, (60, 50)).astype("float32")
    dtm[rng.random(dtm.shape) < 0.05] = np.nan
    for row in range(60):
        dtm[row, : row % 7] = np.nan
    res_x, res_y = 0.3, 0.2
    profile = dict(driver="GTiff", width=50, height=60, count=1, dtype="float32", crs="EPSG:3400",
                   transform=from_origin(500000, 6000000, res_x, res_y), nodata=-9999)
    with rasterio.open(tmp_path / "dtm.tif", "w", **profile) as dst:
        dst.write(np.where(np.isnan(dtm), -9999, dtm), 1)

    script = Path(r_common.__file__).parent / "r_scripts_collection.r"
    r_common.r["source"](str(script))
    smooth = r_common.robjects.r(
        "function(src, out, radius, by) terra::writeRaster(smooth_raster(terra::rast(src), radius, by), out, "
        "overwrite = TRUE, datatype = 'FLT8S')"
    )
    smooth(str(tmp_path / "dtm.tif"), str(tmp_path / "r.tif"), 1.5, smooth_by)
    r_values = _read(tmp_path / "r.tif")[0]
    py_values = smoothing.smooth_raster(dtm, circle_kernel(1.5, res_x, res_y), smooth_by)
    np.testing.assert_array_equal(np.isnan(r_values), np.isnan(py_values))
    np.testing.assert_allclose(r_values, py_values, rtol=0, atol=1e-9, equal_nan=True)


# --- pipelines of the real tools ------------------------------------------------------------


def test_every_accepted_kind_has_a_producer():
    tools = pipeline._tool_params()
    produced = {kind for api in tools for kind in pipeline.produced_kinds(api)}
    accepted = {kind for api in tools for kind in pipeline.linkable_inputs(api).values()}
    assert accepted <= produced


def test_ndtm_links_to_a_lidar_dtm():
    csf = pipeline.new_step("rpy_gnd_csf")
    dtm = pipeline.new_step("rpy_dtm_by")
    hh = pipeline.new_step("rpy_PC2hummock_hollow")
    assert pipeline.default_links([csf, dtm, hh], "ndtm_fr_dtmraster") == {"in_dtm": dtm["id"]}
    assert pipeline.produced_kinds("ndtm_fr_dtmraster") == {"ndtm": ("out_folder", ["ndtm_*m.tif"])}


def test_mapping_tools_link_to_lines_footprints_and_lidar_chm(tmp_path):
    chm = pipeline.new_step("rpy_CHM_DSM_by", {"in_las_folder": "las", "out_folder": tmp_path.as_posix()})
    seeds = pipeline.new_step("check_seed_line", {"out_line": "lines.gpkg|seed_lines_checked"})
    centerline = pipeline.new_step("centerline", {"out_line": "lines.gpkg|centerline"})
    footprint = pipeline.new_step("canopy_footprint_absolute", {"out_footprint": "lines.gpkg|footprint"})

    assert pipeline.default_links([chm], "check_seed_line") == {"in_raster": chm["id"]}
    assert pipeline.default_links([chm, seeds], "centerline") == {
        "in_line": seeds["id"],
        "in_raster": chm["id"],
    }
    assert pipeline.default_links([chm, seeds, centerline], "canopy_footprint_absolute") == {
        "in_line": centerline["id"], "in_chm": chm["id"]
    }
    assert pipeline.default_links([chm, seeds, centerline, footprint], "ground_footprint") == {
        "in_line": centerline["id"], "in_footprint": footprint["id"]
    }

    # a vector output is passed on as is; a CHM link reads the CHM raster in the output folder
    (tmp_path / "Merged_TIN_CHM.tif").write_text("")
    steps = [chm, seeds, centerline]
    pipeline.relink(steps)
    args = pipeline.resolve_step_args(steps, 2)
    assert args["in_line"] == "lines.gpkg|seed_lines_checked"
    assert args["in_raster"] == (tmp_path / "Merged_TIN_CHM.tif").as_posix()
