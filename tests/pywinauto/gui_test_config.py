"""
GUI test configuration: test data paths and tool parameter values.

All file paths point to existing test data in  beratools/modules/mapping/tests/data/.
Output files go to a temporary directory created per test session.
"""

from pathlib import Path

TESTDATA_DIR = Path(__file__).resolve().parents[2] / "beratools" / "modules" / "mapping" / "tests" / "data"


def make_test_data(testdata_dir, output_dir):
    """
    Build TEST_DATA dict with resolved paths.

    Args:
        testdata_dir: Path to beratools/modules/mapping/tests/data/ with existing .gpkg and .tif files.
        output_dir: Path to a temporary output directory for test results.
    """
    return {
        "Vertex Optimization": {
            "in_line": {
                "path": str(testdata_dir / "integration_aoi.gpkg"),
                "layer": "seed_lines_checked",
            },
            "in_raster": {
                "path": str(testdata_dir / "chm_aoi.tif"),
            },
            "search_distance": 5.0,
            "line_radius": 15,
            "out_line": {
                "path": str(output_dir / "gui_test_output.gpkg"),
                "layer": "seed_lines_vo",
            },
        },
    }


# Parameter type lookup from the modules' tools.json (variable -> type info)
PARAM_TYPES = {
    # Check Seed Lines
    "in_line": {"type": "file", "subtype": "vector"},
    "in_raster": {"type": "file", "subtype": "raster"},
    "chm_footprint_shrink": {"type": "number", "subtype": "float"},
    "clip_to_chm_footprint": {"type": "list", "subtype": "bool"},
    "out_line": {"type": "file", "subtype": "vector"},
    "remove_short_lines": {"type": "list", "subtype": "bool"},
    "minimum_line_length": {"type": "number", "subtype": "float"},
    "snap_close_endpoints": {"type": "list", "subtype": "bool"},
    "snap_tolerance": {"type": "number", "subtype": "float"},
    "group_lines": {"type": "list", "subtype": "bool"},
    "densify_long_lines": {"type": "list", "subtype": "bool"},
    "max_segment_length": {"type": "number", "subtype": "float"},
    # Vertex Optimization
    "search_distance": {"type": "number", "subtype": "float"},
    "line_radius": {"type": "number", "subtype": "int"},
    "optimize_internal_vertices": {"type": "list", "subtype": "bool"},
    # Centerline
    "proc_segments": {"type": "list", "subtype": "bool"},
    # Canopy Footprint (Absolute)
    "in_chm": {"type": "file", "subtype": "raster"},
    "corridor_thresh": {"type": "number", "subtype": "float"},
    "max_ln_width": {"type": "number", "subtype": "float"},
    "exp_shk_cell": {"type": "number", "subtype": "int"},
    "out_footprint": {"type": "file", "subtype": "vector"},
    # Canopy Footprint (Relative)
    "out_centerline": {"type": "file", "subtype": "vector"},
    "off_ln_dist": {"type": "number", "subtype": "float"},
    "canopy_percentile": {"type": "list", "subtype": "int"},
    "canopy_thresh_percentage": {"type": "number", "subtype": "float"},
    "tree_radius": {"type": "number", "subtype": "float"},
    "max_line_dist": {"type": "number", "subtype": "float"},
    "canopy_avoidance": {"type": "number", "subtype": "float"},
    "exponent": {"type": "number", "subtype": "int"},
    # Ground Footprint
    "in_footprint": {"type": "file", "subtype": "vector"},
    "n_samples": {"type": "number", "subtype": "int"},
    "offset": {"type": "number", "subtype": "float"},
    "max_width": {"type": "list", "subtype": "bool"},
}


# Tool-specific parameter labels from the modules' tools.json
TOOL_PARAM_LABELS = {
    "Vertex Optimization": {
        "in_line": "Input Line",
        "in_raster": "CHM Raster",
        "search_distance": "Vertex searching distance (m)",
        "line_radius": "Line Processing Radius",
        "optimize_internal_vertices": "Optimize Internal Vertices",
        "out_line": "Optimized Line",
    },
}
