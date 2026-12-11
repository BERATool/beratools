# Raster2Products

Tools that make rasters from other rasters, such as a DTM. They run in Python and need no R; they
read large rasters in tiles and process each tile in parallel.

| Tool | `bt` subcommand | Details |
|------|-----------------|---------|
| [Normalized DTM from DTM Raster](user/ndtm_fr_dtmraster.md) | `ndtm_fr_dtmraster` | Subtracts a smoothed DTM from a DTM, so hummocks are positive and hollows negative. |
| [CHM from DSM and DTM Rasters](user/chm_fr_dsm_dtm.md) | `chm_fr_dsm_dtm` | Subtracts a DTM from a DSM, resampling the DTM onto the DSM's grid, and checks that the two cover each other and share a vertical datum. |

This site covers the Raster2Products module. Installation, the GUI, the `bt` command and
pipelines are in the [BERA Tools Guide](https://beratool.github.io/beratools/).
