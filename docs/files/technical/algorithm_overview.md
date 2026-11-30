# Algorithm Overview

BERA Tools processes line mapping in a staged pipeline:

1. **Seed line quality control** (`Check Seed Lines`)
2. **Optional geometry refinement** (`Vertex Optimization`)
3. **Centerline extraction** (`Centerline`)
4. **Canopy corridor delineation** (`Canopy Footprint Absolute/Relative`)
5. **Ground footprint derivation** (`Ground Footprint`)

## Shared technical assumptions

- Vector and raster inputs should use compatible CRS.
- Distance-based operations assume projected units (meters).
- Tool scripts act as thin interfaces; core logic lives in each module's `algo_*.py` files under `beratools/modules`.

## Where to go next

- Architecture:
  - [System Overview](architecture/system_overview.md)
  - [Execution Pipeline](architecture/execution_pipeline.md)
  - [Tool Runtime Model](architecture/tool_runtime_model.md)
- Mapping tools:
  - [Check Seed Lines](https://beratool.github.io/beratools/mapping/technical/algorithms/check_seed_line/)
  - [Vertex Optimization](https://beratool.github.io/beratools/mapping/technical/algorithms/vertex_optimization/)
  - [Centerline](https://beratool.github.io/beratools/mapping/technical/algorithms/centerline/)
  - [Smooth Centerline](https://beratool.github.io/beratools/mapping/technical/algorithms/smooth_centerline/)
  - [Canopy Footprint (Absolute)](https://beratool.github.io/beratools/mapping/technical/algorithms/canopy_footprint_absolute/)
  - [Canopy Footprint (Relative)](https://beratool.github.io/beratools/mapping/technical/algorithms/canopy_footprint_relative/)
  - [Ground Footprint](https://beratool.github.io/beratools/mapping/technical/algorithms/ground_footprint/)
  - [Footprint Plots and Subplots](https://beratool.github.io/beratools/mapping/technical/algorithms/footprint_plots/)
- PC2Products (LiDAR) tools:
  - [PC2Products Tool Overview](https://beratool.github.io/beratools/pc2products/technical/pc2products_overview/)
  - [How the PC2Products Tools Run](https://beratool.github.io/beratools/pc2products/technical/tool_behaviour/)
  - [How the LiDAR Tools Tile a Point Cloud](https://beratool.github.io/beratools/pc2products/technical/lidar_density_tiling/)
- Raster2Products tools:
  - [Raster Smoothing and Normalized DTM](https://beratool.github.io/beratools/raster2products/technical/algorithms/raster_smoothing/)
