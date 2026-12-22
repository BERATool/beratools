# Normalize LiDAR Data

Height-normalizes the point cloud with `lidR::normalize_height`: the terrain is interpolated from the
ground points (class 2) and subtracted from every point, so Z becomes height above ground. Each
point's elevation is kept in a `Zref` attribute (4 bytes per point), which also tells the other tools
that the file is normalized without reading its points. Noise
(class 7) is dropped when the tiles are read. The data must be ground-classified, so run
[Ground Classify Using CSF](gnd_csf.md) first if it isn't.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `in_las_folder` | directory | Yes | Folder containing the ground-classified LAS/LAZ tiles. |
| `out_folder` | directory (output) | Yes | Folder for the normalized tiles. |
| `style` | `tin` \| `idw` \| `kriging` | Yes | Terrain interpolation algorithm: `tin()`, `knnidw()` or `kriging()`. The default is `tin`. An invalid value falls back to `tin`. |
| `buffer` | float | No | Width in metres of the strip of neighbouring points read around each tile, so the terrain doesn't break at the tile edges. It must bridge the widest gap between ground points at a tile edge, such as under dense canopy, buildings or water. The default is `30`. A smaller buffer reads fewer points, so dense data fits in less memory and can be split into smaller tiles: see [Choosing the buffer](#choosing-the-buffer). |
| `tiling` | `auto` \| `by_file` \| `tiling` | No | How the data is split into tiles (see [Tiling](../technical/tool_behaviour.md#how-all-the-tools-behave)). The default is `auto`. |
| `laz` | bool | No | `False` writes LAS, which is faster to read; `True` writes compressed LAZ, about a third of the size. Either way the elevations are kept in the `Zref` attribute. The default is `False`. An output folder can't hold both formats: the tool stops if it already holds its outputs in the other format, since the next tool would read every point twice. |
| `skip_existing` | bool | No | Set to `True` to resume a run that stopped: tiles whose outputs are complete are skipped (see [Resuming a run](../technical/tool_behaviour.md#how-all-the-tools-behave)). The default is `False`. |
| `processes` | int | No | Requested number of parallel workers. |

A tile whose ground points are fewer than 3 or lie on a line, such as a file of a few points all
at Z = 0 and none of them ground, can't be normalized: it is left out, with no output file, and
the run ends with a warning naming it (see
[Tiles left out](../technical/tool_behaviour.md#how-all-the-tools-behave)).

Output: one `<out_folder>/n_<tile>.las` (`.laz` with `laz` set to `True`) per input tile. Point
[Generate CHM or DSM from LiDAR Data](chm_dsm.md) at the output folder to get a CHM.

## Choosing the buffer

Every tile is read with `buffer` metres of its neighbours' points, which are dropped again before
the tile is written. The buffer must hold ground points beyond the widest gap in the ground at a
tile edge, or the points near that edge can't be normalized from triangles that span it. A larger
buffer is safe but costs memory, and with dense data it is the buffer that sets the smallest tile
that fits: a 25 m tile with a 30 m buffer reads 85 × 85 m, with a 20 m buffer 65 × 65 m, 42% fewer
points.

The 30 m default suits most data. With dense drone LiDAR it can run out of memory
(`std::bad_alloc`), and a smaller buffer lets the tool split the densest tiles small enough to fit.
But a tile whose buffer holds no ground points that span an area can't be normalized, and is left
out: the tool names each such tile as it goes, and at the end says how many tiles and points are
missing from the output. Their points are usually under dense canopy, a building, water or a steep
bank wider than the buffer, and a larger buffer normalizes them. If the run doesn't fit with a
larger buffer, fewer processes leave each worker more memory.

On one site of 605 points/m² on average, and up to 3,200 in 50 m tiles, every point lay within
18.2 m of a ground point (99% within 8 m). With about 14 GB of memory free, normalization ran out
of memory with a 30 m buffer and also with 20 m. With 10 m it finished, but left out 2 of 371 tiles
(110,155 points) on a steep bank with no ground within 10 m; those 2 tiles normalized with 30 m.
So pick a buffer wider than the widest gap in the ground if it fits in memory, and check the
summary at the end of the run for tiles left out.

```python
from beratools.modules.pc2products.rpy_normalized_PC import rpy_normalized_PC

rpy_normalized_PC(in_las_folder="tests/data/LiDAR",
                  out_folder="tests/data/LiDAR",
                  style="tin")
```

## Command line

```bash
bt normalize   # show the parameters
bt normalize --in_las_folder <las_dir> --out_folder <out_dir> --style tin
bt normalize --in_las_folder <las_dir> --out_folder <out_dir> --style tin --buffer 20   # dense data
```
