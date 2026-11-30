"""
Copyright (C) 2025 Applied Geospatial Research Group.

This script is licensed under the GNU General Public License v3.0.
See <https://gnu.org/licenses/gpl-3.0> for full license details.

Author: Richard Zeng

Description:
    This script is part of the BERA Tools.
    Webpage: https://github.com/BERATool/beratools

    The purpose of this script is to move line vertices to the right
    seismic line courses for improved alignment and analysis in
    geospatial data processing.

    The vertex grouping / anchor / least-cost-path machinery is shared with
    seed line correction and lives in ``algo_seed_line_correction``. This
    module only adds the file-based input pre-cleaning and output writing
    used by the Vertex Optimization tool.
"""

from pathlib import Path

import geopandas as gpd
import pandas as pd

import beratools.core.constants as bt_const
import beratools.modules.mapping.algo_common as algo_common
import beratools.modules.mapping.algo_merge_lines as algo_merge_lines
import beratools.modules.mapping.algo_vertex_preclean as algo_vertex_preclean
import beratools.utility.spatial_common as sp_common
from beratools.modules.mapping.algo_seed_line_correction import (  # noqa: F401  (re-exported)
    SeedLineCorrection,
    _SingleLine,
    _Vertex,
    update_line_end_pt,
)


class VertexGrouping(SeedLineCorrection):
    """A class used to group vertices and perform vertex optimization."""

    process_label = "Vertex optimization"

    def prepare_lines(self, lines_gdf=None):
        print(f"Preparing lines...{self.in_line}", flush=True)
        print(f"in_file: {self.in_line}, in_layer: {self.in_layer}")

        if lines_gdf is None:
            lines_gdf = algo_common.read_geospatial_file(self.in_line, layer=self.in_layer)

        lines_gdf = algo_vertex_preclean.preclean_vertices(
            lines_gdf,
            self.close_distance,
            self.min_segment_length,
            self.angle_tol,
        )
        self._index_lines(lines_gdf)

    def _compute_processes(self):
        processes = self.processes
        if self.optimize_internal_vertices and (processes is None or int(processes) <= 0):
            processes = 1
        return processes

    def save_all_layers(self, line_file):
        out_file, out_layer = sp_common.decode_file_layer(line_file)
        line_file = Path(line_file)

        if not self.line_list:
            lines = algo_common.read_geospatial_file(self.in_line, layer=self.in_layer)
            if lines is None:
                print(f"No output written to: {line_file} (failed to read input lines)", flush=True)
                return

            lines = lines.iloc[0:0]
            lines = algo_common.clean_geometries(
                lines,
                stage="output",
                out_file=out_file,
                layer="rejected_output_vertex_optimization_lines",
            )
            lines.to_file(out_file, layer=out_layer)
            print(f"Saved output to: {line_file}", flush=True)
            return

        lines = pd.concat(self.line_list, ignore_index=True)

        if self.optimize_internal_vertices and bt_const.BT_UID in lines.columns:
            # join the segments back into their input rows, keeping each row's BT_GROUP
            lines = algo_merge_lines.run_line_merge(lines, merge_group=True, group_field=bt_const.BT_UID)
            lines = algo_common.restore_source_seg(lines)

        lines = algo_common.clean_geometries(
            lines,
            stage="output",
            out_file=out_file,
            layer="rejected_output_vertex_optimization_lines",
        )
        lines.to_file(out_file, layer=out_layer)
        print(f"Saved output to: {line_file}", flush=True)

        if bt_const.BT_DEBUGGING:
            aux_file = algo_common.get_aux_path(out_file)
            lc_paths, anchors, vertices = [], [], []
            for item in self.vertex_grp:
                if item.centerlines:
                    lc_paths.extend(g for g in item.centerlines if g is not None)
                if item.anchors:
                    anchors.extend(g for g in item.anchors if g is not None)
                if item.vertex_opt:
                    vertices.append(item.vertex_opt)

            gpd.GeoDataFrame(geometry=lc_paths, crs=lines.crs).to_file(aux_file, layer="lc_paths")
            gpd.GeoDataFrame(geometry=anchors, crs=lines.crs).to_file(aux_file, layer="anchors")
            gpd.GeoDataFrame(geometry=vertices, crs=lines.crs).to_file(aux_file, layer="vertices")
