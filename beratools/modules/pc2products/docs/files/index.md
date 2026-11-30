# PC2Products (LiDAR)

LiDAR point cloud processing. These tools run R and [lidR](https://r-lidar.github.io/lidRbook/)
through [rpy2](https://rpy2.github.io/), so they need R in the environment (see
[Installation](https://beratool.github.io/beratools/user/installation/)).

| Tool | `bt` subcommand | Details |
|------|-----------------|---------|
| [LiDAR data info](user/las_info.md) | `las_info` | Prints the CRS, extent, density and normalization status of a dataset. |
| [Raster Cell size from LiDAR data](user/cellsize.md) | `cellsize` | Recommends a raster cell size from the point density. |
| [Build LiDAR Spatial Index](user/lidar_index.md) | `lidar_index` | Builds the .lax spatial index of the LAS/LAZ files that have none. |
| [Tile LiDAR Data](user/lidar_tile.md) | `tile` | Splits the LiDAR files of a folder into tiles sized by the point density. |
| [Ground Classify Using CSF](user/gnd_csf.md) | `gnd_csf` | Classifies ground points with the Cloth Simulation Filter. |
| [Generate DTM from LiDAR Data](user/dtm.md) | `dtm` | Builds a bare-earth DTM with TIN, IDW or kriging. |
| [Normalize LiDAR Data](user/normalize.md) | `normalize` | Subtracts the terrain so that Z is height above ground. |
| [Generate CHM or DSM from LiDAR Data](user/chm_dsm.md) | `chm_dsm` | Builds a CHM from normalized data, or a DSM from the original data. |
| [Detect Hummock and Hollow from LiDAR Data](user/hummock_hollow.md) | `hh` | Maps hummocks, hollows and lawns relative to a smoothed terrain. |
| [Surface Water Mapping](user/surface_water.md) | `surface_water` | Classifies surface water from a true-colour orthomosaic. |
| [Depth-to-Water from Surface Water](user/dtw.md) | `dtw` | Kriges a water table from surface water and computes depth to water. |
| [Seismic Line Disturbance Analysis](user/seismic_line_analysis.md) | `line_analysis` | Compares seismic line segments with the surrounding peatland by disturbance class. |

This site covers the PC2Products (LiDAR) module. Installation, the GUI, the `bt` command and
pipelines are in the [BERA Tools Guide](https://beratool.github.io/beratools/).
