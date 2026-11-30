# Overview

## BERA Tools

BERA Tools is a suite of utilities for mapping, analyzing, and processing forest linear disturbances. It provides both command-line and GUI interfaces, along with a set of modular tools for various workflows.
![BERA logo](screenshots/bt_gui.png)

BERA Tools provide tools for enhanced delineation and attribution of
linear disturbances in forests.

## Key Features

- Line cleanup and quality control
- Vertex optimization using raster guidance
- Automatic centerline generation
- Multiple footprint methods: absolute, relative, fixed-width
- Small, scriptable command-line tools for batch processing
- LiDAR point cloud processing (PC2Products): ground classification, DTM, height normalization,
  CHM/DSM, hummock/hollow mapping, surface water, depth to water and seismic line statistics
- Raster processing (Raster2Products): normalized DTM from a DTM raster
- Drag-and-drop pipelines in the GUI that chain tools and link each step's inputs to earlier outputs

## Data Formats & Conventions

- Supported vector: GeoPackage, Shapefile
- Supported raster: GeoTIFF
- Supported point clouds: LAS / LAZ, read from a folder as a lidR `LAScatalog`
- Vector layers in a GeoPackage are given as `file.gpkg|layer`
- Use a projected coordinate system in metres

## Support & Contributions

- See the repository README for detailed examples.
- Contributions welcome via issues and pull requests. Include tests and minimal reproducible examples.

## Tool Boxes

### Mapping

| Tool | Details |
|------|---------|
| [Check Seed Line](https://beratool.github.io/beratools/mapping/user/check_seed_line/) | Groups and splits input lines for seed line quality control. |
| [Vertex Optimization](https://beratool.github.io/beratools/mapping/user/vertex_optimization/) | Optimizes line vertices using raster data for improved delineation. |
| [Centerline](https://beratool.github.io/beratools/mapping/user/centerline/) | Generates centerlines from input lines and raster data. |
| [Line Footprint (Absolute)](https://beratool.github.io/beratools/mapping/user/canopy_footprint_abs/) | Generates line footprints based on absolute canopy thresholds. |
| [Line Footprint (Relative)](https://beratool.github.io/beratools/mapping/user/canopy_footprint_rel/) | Creates dynamic line footprints using least-cost corridor and relative thresholds. |
| [Line Footprint (Fixed Width)](https://beratool.github.io/beratools/mapping/user/ground_footprint/) | Computes fixed-width line footprints and associated statistics. |

### PC2Products (LiDAR)

These tools run R and [lidR](https://r-lidar.github.io/lidRbook/) through
[rpy2](https://rpy2.github.io/), so they need R in the environment (see
[Installation](user/installation.md)).

| Tool | `bt` subcommand | Details |
|------|-----------------|---------|
| [LiDAR data info](https://beratool.github.io/beratools/pc2products/user/las_info/) | `las_info` | Prints the CRS, extent, density and normalization status of a dataset. |
| [Raster Cell size from LiDAR data](https://beratool.github.io/beratools/pc2products/user/cellsize/) | `cellsize` | Recommends a raster cell size from the point density. |
| [Ground Classify Using CSF](https://beratool.github.io/beratools/pc2products/user/gnd_csf/) | `gnd_csf` | Classifies ground points with the Cloth Simulation Filter. |
| [Generate DTM from LiDAR Data](https://beratool.github.io/beratools/pc2products/user/dtm/) | `dtm` | Builds a bare-earth DTM with TIN, IDW or kriging. |
| [Normalize LiDAR Data](https://beratool.github.io/beratools/pc2products/user/normalize/) | `normalize` | Subtracts the terrain so that Z is height above ground. |
| [Generate CHM or DSM from LiDAR Data](https://beratool.github.io/beratools/pc2products/user/chm_dsm/) | `chm_dsm` | Builds a CHM from normalized data, or a DSM from the original data. |
| [Detect Hummock and Hollow from LiDAR Data](https://beratool.github.io/beratools/pc2products/user/hummock_hollow/) | `hh` | Maps hummocks, hollows and lawns relative to a smoothed terrain. |
| [Surface Water Mapping](https://beratool.github.io/beratools/pc2products/user/surface_water/) | `surface_water` | Classifies surface water from a true-colour orthomosaic. |
| [Depth-to-Water from Surface Water](https://beratool.github.io/beratools/pc2products/user/dtw/) | `dtw` | Kriges a water table from surface water and computes depth to water. |
| [Seismic Line Disturbance Analysis](https://beratool.github.io/beratools/pc2products/user/seismic_line_analysis/) | `line_analysis` | Compares seismic line segments with the surrounding peatland by disturbance class. |

### Raster2Products

These tools make rasters from other rasters, such as a DTM. They run in Python and need no R; they
read large rasters in tiles and process each tile in parallel.

| Tool | `bt` subcommand | Details |
|------|-----------------|---------|
| [Normalized DTM from DTM Raster](https://beratool.github.io/beratools/raster2products/user/ndtm_fr_dtmraster/) | `ndtm_fr_dtmraster` | Subtracts a smoothed DTM from a DTM, so hummocks are positive and hollows negative. |
