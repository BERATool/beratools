# CHM from DSM and DTM Rasters

Makes a canopy height model (CHM) from a digital surface model (DSM) and a digital terrain model
(DTM) you already have: the DSM minus the DTM, with heights under 0 set to 0. Use it when the DSM
and the DTM come from different sources or runs, for example a photogrammetric DSM over a LiDAR
DTM. When you start from a point cloud,
[Generate CHM and DSM from LiDAR Data](https://beratool.github.io/beratools/pc2products/user/chm_dsm/)
makes the CHM directly.

The DSM and the DTM can each be one raster or a folder of GeoTIFFs, in any combination. They don't
need to share a grid, a cell size, a CRS or a tiling: the tool fits the DTM to the DSM.

The tool:

1. Reads the DTM. A folder of DTM files is read as one mosaic, as in
   [Normalized DTM from DTM Raster](ndtm_fr_dtmraster.md): the files must share the CRS, the cell
   size and the grid, and where they overlap the first file in name order wins. The DTM must have a
   CRS.
2. For each DSM file, checks that it has a CRS and that the DTM lies under it. A DSM file the DTM
   doesn't reach is skipped with a warning.
3. Resamples the DTM onto the DSM file's grid, reprojecting it when its CRS differs. Where the DTM's
   cells are smaller than the DSM's (by more than 1.5 times), each DSM cell gets the **average** of
   the DTM under it. Otherwise it gets the **bilinear** interpolation, which follows the ground
   smoothly between the DTM's cells. The DSM is never resampled, so the canopy keeps its detail.
4. Subtracts the DTM from the DSM in windows of up to `tile_size` cells per side, and sets heights
   under 0 to 0. A cell gets a height only where both the DSM and the DTM have a value.
5. Checks each CHM before keeping it:
    - **Coverage**: if the DTM lies under less than 95% of the DSM's cells that have a value, it
      warns. The CHM has no value on the cells without DTM.
    - **Vertical datum**: if the DTM is more than 1 m above the DSM on more than half of the cells,
      the two don't measure from the same vertical datum or in the same units, or the DSM and the
      DTM are swapped. The tool stops with an error and keeps no CHM. On more than 1% of the cells
      it only warns.
    - **Units**: if the CHM's median height is over 60 m, taller than nearly any canopy, it warns
      that the DSM and the DTM may be in different units (feet and metres) or datums.

The heights are in the DSM's vertical units. The checks take those units to be metres.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `in_dsm` | raster or folder | Yes | DSM, for example `Merged_TIN_DSM.tif` from Generate CHM and DSM from LiDAR Data, or a folder of DSM GeoTIFFs (`*.tif`). Each DSM file gives one CHM on its grid. In the GUI, `...` picks a file and `Folder...` a folder. |
| `in_dtm` | raster or folder | Yes | DTM, for example `Merged_TIN_DTM.tif` from [Generate DTM from LiDAR Data](https://beratool.github.io/beratools/pc2products/user/dtm/) or a GDAL `.vrt`, or a folder of DTM GeoTIFFs on one grid. |
| `out_folder` | directory (output) | Yes | Folder for the CHMs. |
| `tile_size` | int | No | Cells per side of the windows each DSM file is processed in. The default is `2000`. Smaller windows use less memory. Where the DTM's cells are smaller than the DSM's, the windows are made smaller in proportion, so the DTM read for a window stays about as large. |
| `skip_existing` | bool | No | Set to `true` to resume a run that stopped: the CHMs already in `out_folder` that are complete are kept, and only the others are made. The default is `false`. Each CHM is written as `<name>.partial.tif` and renamed when complete, so a CHM the run was writing when it stopped is made again. Use it only with the same inputs: a CHM's name records only its DSM file's name. |

| Output | Contents |
|--------|----------|
| `chm_<DSM file name>.tif` | CHM (in the DSM's units), on the DSM file's grid and in its CRS. One per DSM file the DTM lies under. |

In a DSM or DTM folder, these files are not read:

- `chm_*` files: this tool's outputs. The outputs can therefore go into the DSM folder itself.
- `Merged_*` files: the mosaic that the LiDAR tools write next to their tiles, which would overlap
  every tile.
- `*.partial.tif` files: partly written files.

Generate CHM and DSM from LiDAR Data writes its `*_CHM.tif` and `*_DSM.tif` tiles into one folder.
So when some files in the DSM folder are named `*_DSM.tif`, only those are read; when some files in
the DTM folder are named `*_DTM.tif`, only those are read. That folder can then be given as it is.

The tool runs in Python (rasterio and GDAL) and needs no R. GDAL resamples the DTM on `processes`
threads (all CPU cores but one by default).

```python
from beratools.modules.raster2products.chm_fr_dsm_dtm import chm_fr_dsm_dtm

chm_fr_dsm_dtm(in_dsm="dsm/Merged_TIN_DSM.tif", in_dtm="dtm/Merged_TIN_DTM.tif", out_folder="chm")
# the DSM tiles of Generate CHM and DSM from LiDAR Data over a folder of DTM tiles
chm_fr_dsm_dtm(in_dsm="chm_dsm", in_dtm="dtm", out_folder="chm")
```

The function returns the list of the CHMs written, with those that `skip_existing` kept.

## Command line

```bash
bt chm_fr_dsm_dtm   # show the parameters
bt chm_fr_dsm_dtm --in_dsm dsm/Merged_TIN_DSM.tif --in_dtm dtm/Merged_TIN_DTM.tif --out_folder <out_dir>
bt chm_fr_dsm_dtm --in_dsm chm_dsm --in_dtm dtm --out_folder <out_dir>
```
