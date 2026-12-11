# LiDAR data info

Prints a summary of the LiDAR dataset to the console. It doesn't write any files.

| Item | How it's calculated |
|------|---------------------|
| Data format | LAS version (`Major.Minor`) of the first file |
| CRS / EPSG / Units | `sf::st_crs` of the catalog. Reports `Unknown` if the CRS is missing. |
| Extent | min X, max X, min Y, max Y across all tiles |
| Area | Catalog area in km² |
| Total Points | Sum of the point records in all tiles |
| Density | Total points / area, in pts/m² |
| Total Files | Number of LAS/LAZ files |
| Normalized | Checked for every file, by the first of: a `Zref` attribute in its header (written by Normalize LiDAR Data) means normalized; a lowest point (header Min Z) above 100 m means not normalized; otherwise the mean \|Z\| of its ground points, from a 100 m square at the file's centre, below 1 m means normalized. Files without ground points aren't counted. `YES`, `NO`, or `MIXED` with the files that aren't normalized. The tools that need to know (CHM or DSM, DTM, Detect Hummock and Hollow) make the same check and stop on a mixed folder. |
| Ground Z Range (sample) | Min and max Z of the ground points read for that check |
| Z Range | Min and max Z of all points of all files, from the file headers |

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `in_las_folder` | directory | Yes | Folder containing the input LAS/LAZ tiles. |
| `processes` | int | No | Requested number of parallel workers. |

```python
from beratools.modules.pc2products.rpy_las_info import rpy_las_info

rpy_las_info(in_las_folder="tests/data/LiDAR")
```

![LiDAR data info in the BERA Tools GUI, showing the dataset summary in the log](../screenshots/pc2products_gui_las_info.png)

## Command line

```bash
bt las_info   # show the parameters
bt las_info --in_las_folder <las_dir>
```
