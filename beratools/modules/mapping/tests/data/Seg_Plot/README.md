# Seg_Plot sample data

Sample data from [SegLine](https://github.com/IrinaTerentieva/SegLine) by Irina Terentieva,
copied unchanged from its `sample_data/` folder at commit
[`470de9d`](https://github.com/IrinaTerentieva/SegLine/tree/470de9d015560112fd54ce6a88188bb0542fe591/sample_data).

SegLine is licensed under the Apache License 2.0. A copy is in [LICENSE](LICENSE).

| File | Layer | Contents |
|---|---|---|
| `sample_centerlines.gpkg` | `centerlines` | 8 seismic line centerlines in a 1 × 1 km area, EPSG:2956 |
| `sample_footprint.gpkg` | `footprint` | 8 footprint polygons, one per centerline, with a `width` column (3 to 5 m) |

The lines cross each other in several places and some end on another line, so the data
covers overlap removal as well as plain splitting.

Used by `test_footprint_plots.py`, `test_smooth_centerline.py` and `test_tools.py`
in the Mapping tests to test the Footprint Plots and Smooth Centerline tools, which are
ported from SegLine.
