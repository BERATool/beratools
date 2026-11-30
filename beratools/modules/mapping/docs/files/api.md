# Mapping API Reference

## Tools API

::: beratools.modules.mapping.check_seed_line
::: beratools.modules.mapping.vertex_optimization
::: beratools.modules.mapping.centerline
::: beratools.modules.mapping.canopy_footprint_absolute
::: beratools.modules.mapping.line_footprint_relative
    options:
      members:
        - line_footprint_relative
::: beratools.modules.mapping.ground_footprint

## Core Algorithms

::: beratools.modules.mapping.algo_centerline
    options:
      members:
        - CenterlineParams
        - CenterlineStatus
        - EndPointAnchorResult
        - centerline_is_valid
        - snap_end_to_end
        - find_centerline
        - find_corridor_polygon
        - process_single_centerline
        - find_centerlines
        - regenerate_centerline
        - SeedLine
        - orient_to_split
::: beratools.modules.mapping.line_footprint_functions
    options:
      members:
        - dyn_canopy_cost_raster
        - split_line_fc
        - split_line_npart
        - split_into_segments
        - split_into_equal_nth_segments
        - generate_line_args
        - find_corridor_threshold
        - process_single_line_relative
        - multiprocessing_footprint_relative
        - main_line_footprint_relative
::: beratools.modules.mapping.canopy_threshold_relative
    options:
      members:
        - OperationCancelledException
        - main_canopy_threshold_relative
        - rate_of_change
        - multiprocessing_RofC
        - split_line_fc
        - split_into_segments
        - multiprocessing_percentile
        - cal_percentile_ring
        - copyparallel_lineLRC

## Common Tool Utilities

::: beratools.modules.mapping.common
    options:
      members:
        - remove_nan_from_array
        - split_into_equal_Nth_segments
        - cut_line_by_length
        - chk_df_multipart
        - dyn_fs_raster_stdmean
        - dyn_smooth_cost
        - dyn_np_cost_raster
        - dyn_np_cc_map
        - generate_line_args_DFP_NoClip

