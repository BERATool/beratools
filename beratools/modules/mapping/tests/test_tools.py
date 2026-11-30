"""Test script for the tools in the beratools package."""

from pprint import pprint

from mapping_test_utils import check_file_exists

from beratools.modules.mapping.canopy_footprint_absolute import canopy_footprint_abs
from beratools.modules.mapping.canopy_threshold_relative import main_canopy_threshold_relative
from beratools.modules.mapping.centerline import centerline
from beratools.modules.mapping.check_seed_line import check_seed_line
from beratools.modules.mapping.footprint_plots import footprint_plots
from beratools.modules.mapping.ground_footprint import ground_footprint
from beratools.modules.mapping.line_footprint_functions import main_line_footprint_relative
from beratools.modules.mapping.smooth_centerline import smooth_centerline
from beratools.modules.mapping.vertex_optimization import vertex_optimization
from beratools.utility.spatial_common import decode_file_layer


# Integration TESTS
def test_check_seed_line_tool(tool_arguments_integration):
    """Test for the check_seed_line tool."""
    args_check_seed_line = tool_arguments_integration["args_check_seed_line"]
    pprint(args_check_seed_line)
    check_seed_line(**args_check_seed_line)
    out_file, layer = decode_file_layer(args_check_seed_line["out_line"])
    assert check_file_exists(out_file, layer), "Check Seed Line no output!"


def test_vertex_optimization_tool(tool_arguments_integration):
    """Test for the vertex_optimization tool."""
    args_vertex_optimization = tool_arguments_integration["args_vertex_optimization"]
    pprint(args_vertex_optimization)
    vertex_optimization(**args_vertex_optimization)
    out_file, layer = decode_file_layer(args_vertex_optimization["out_line"])
    assert check_file_exists(out_file, layer), "Vertex Optimization no output!"


def test_centerline_tool(tool_arguments_integration):
    """Test for the centerline tool."""
    args_centerline = tool_arguments_integration["args_centerline"]
    pprint(args_centerline)

    # Call the actual centerline tool (no mocks)
    centerline(**args_centerline)

    # Check if the output file is created
    in_file, layer = decode_file_layer(args_centerline["in_line"])
    assert check_file_exists(in_file, layer), "Centerline no output!"


def test_centerline_tool_pairwise_mode(tool_arguments_integration):
    """Test centerline tool with pairwise guided strategy."""
    args_centerline = tool_arguments_integration["args_centerline_pairwise"]
    pprint(args_centerline)

    centerline(**args_centerline)

    out_file, layer = decode_file_layer(args_centerline["out_line"])
    assert check_file_exists(out_file, layer), "Centerline pairwise mode no output!"


def test_canopy_footprint_abs_tool(tool_arguments_integration):
    """Test for the canopy_footprint_abs tool."""
    args_footprint_abs = tool_arguments_integration["args_footprint_abs"]
    pprint(args_footprint_abs)
    canopy_footprint_abs(**args_footprint_abs)

    out_file, layer = decode_file_layer(args_footprint_abs["out_footprint"])
    assert check_file_exists(out_file, layer), "Footprint Abs no output!"


def test_rel_footprint_tool(tool_arguments_integration):
    """Test for the main_canopy_threshold_relative tool."""
    arg_main_canopy_threshold_relative = tool_arguments_integration["arg_main_canopy_threshold_relative"]
    pprint(arg_main_canopy_threshold_relative)

    out_dyncl_file = main_canopy_threshold_relative(**arg_main_canopy_threshold_relative)
    out_file, layer = decode_file_layer(out_dyncl_file)
    assert check_file_exists(out_file, layer=layer), "Dynamic Centerline output file was not created!"

    arg_main_line_footprint_relative = tool_arguments_integration["arg_main_line_footprint_relative"]
    pprint(arg_main_line_footprint_relative)

    main_line_footprint_relative(**arg_main_line_footprint_relative)
    out_file, layer = decode_file_layer(arg_main_line_footprint_relative["out_footprint"])
    assert check_file_exists(out_file, layer=layer), "Dynamic FP output file was not created!"


def test_footprint_exp_tool(tool_arguments_integration):
    """Test for the adaptive footprint tool."""
    args_footprint_exp = tool_arguments_integration["args_footprint_exp"]
    args_footprint_exp["footprint_mode"] = "adaptive"
    pprint(args_footprint_exp)

    canopy_footprint_abs(**args_footprint_exp)

    out_file, layer = decode_file_layer(args_footprint_exp["out_footprint"])
    assert check_file_exists(out_file, layer), "Footprint Rel no output!"


def test_footprint_adaptive_via_absolute_tool(tool_arguments_integration):
    """Test adaptive mode routed through canopy_footprint_abs."""
    args = tool_arguments_integration["args_footprint_adaptive_via_absolute"]
    pprint(args)

    canopy_footprint_abs(**args)

    out_file, layer = decode_file_layer(args["out_footprint"])
    assert check_file_exists(out_file, layer), "Adaptive via absolute mode no output!"


def test_ground_footprint_tool(tool_arguments_integration):
    """Test for the ground_footprint tool."""
    args_ground_footprint = tool_arguments_integration["args_ground_footprint"]
    ground_footprint(**args_ground_footprint)
    pprint(args_ground_footprint)

    out_file, layer = decode_file_layer(args_ground_footprint["out_footprint"])
    assert check_file_exists(out_file, layer), "Ground footprint no output!"


def test_smooth_centerline_tool(tool_arguments_integration):
    """Test for the smooth_centerline tool on the Seg_Plot sample lines."""
    args_smooth_centerline = tool_arguments_integration["args_smooth_centerline"]
    pprint(args_smooth_centerline)
    smooth_centerline(**args_smooth_centerline)

    out_file, layer = decode_file_layer(args_smooth_centerline["out_line"])
    assert check_file_exists(out_file, layer), "Smooth Centerline no output!"


def test_footprint_plots_tool(tool_arguments_integration):
    """Test for the footprint_plots tool on the Seg_Plot sample footprints."""
    args_footprint_plots = tool_arguments_integration["args_footprint_plots"]
    pprint(args_footprint_plots)
    footprint_plots(**args_footprint_plots)

    for key in ("out_plot", "out_subplot"):
        out_file, layer = decode_file_layer(args_footprint_plots[key])
        assert check_file_exists(out_file, layer), f"Footprint Plots no {key} output!"


# CLEANUP TESTS
def test_cleanup_output_files(cleanup_output_files):
    # Your test code goes here
    # The cleanup will automatically run after the test finishes
    pass
