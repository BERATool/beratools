# Mapping

Tools for delineating and attributing forest linear disturbances: line quality control,
vertex optimization, centerlines and footprints.

| Tool | `bt` subcommand | Details |
|------|-----------------|---------|
| [Check Seed Lines](user/check_seed_line.md) | `check_line` | Groups and splits input lines for seed line quality control. |
| [Vertex Optimization](user/vertex_optimization.md) | `vertex_opt` | Optimizes line vertices using raster data for improved delineation. |
| [Centerline](user/centerline.md) | `centerline` | Generates centerlines from input lines and raster data. |
| [Smooth Centerline](user/smooth_centerline.md) | `smooth_line` | Removes sharp corners from centerlines and keeps the rest of each line unchanged. |
| [Canopy Footprint (Absolute Threshold)](user/canopy_footprint_abs.md) | `footprint_abs` | Generates line footprints based on absolute canopy thresholds. |
| [Canopy Footprint (Relative Threshold)](user/canopy_footprint_rel.md) | `footprint_rel` | Creates dynamic line footprints using least-cost corridor and relative thresholds. |
| [Ground Footprint](user/ground_footprint.md) | `footprint_grd` | Computes fixed-width line footprints and associated statistics. |
| [Footprint Plots and Subplots](user/footprint_plots.md) | `footprint_plots` | Splits line footprints into plots and subplots along their centerlines. |

This site covers the Mapping module. Installation, the GUI, the `bt` command and
pipelines are in the [BERA Tools Guide](https://beratool.github.io/beratools/).
