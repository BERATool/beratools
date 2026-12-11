"""Tiles that only touch the data's edge are left out (edge_only in r_scripts_collection.r)."""

import os

import pytest

pytest.importorskip("rpy2")


@pytest.fixture(scope="module")
def edge_only():
    from beratools.modules.pc2products import r_common

    r_common.initialize_r()
    script = os.path.join(os.path.dirname(r_common.__file__), "r_scripts_collection.r")
    r_common.r["source"](script)
    r = r_common.r

    def call(tiles, files):
        """tiles: (xmin, ymin, xmax, ymax) each; files: (Min.X, Max.X, Min.Y, Max.Y) each."""
        col = lambda rows, i: r.c(*[float(row[i]) for row in rows])  # noqa: E731
        extents = r["data.frame"](**{"Min.X": col(files, 0), "Max.X": col(files, 1),
                                     "Min.Y": col(files, 2), "Max.Y": col(files, 3)})
        return list(r_common.robjects.globalenv["edge_only"](
            col(tiles, 0), col(tiles, 1), col(tiles, 2), col(tiles, 3), extents))

    return call


def test_a_tile_past_a_hair_of_the_data_is_left_out(edge_only):
    # the ASPEN sample: its points start 0.04 mm west of 345000, on a 125 m tile edge
    files = [(344999.99996, 345200.0, 6135450.0, 6135800.0)]
    tiles = [
        (344875.0, 6135500.0, 345000.0, 6135625.0),  # only the 0.04 mm: left out
        (345000.0, 6135500.0, 345125.0, 6135625.0),  # the data
        (345125.0, 6135375.0, 345250.0, 6135500.0),  # the data's corner, 50 m of it
    ]
    assert edge_only(tiles, files) == [True, False, False]


def test_a_tile_inside_one_of_several_files_is_kept(edge_only):
    files = [(0.0, 100.0, 0.0, 100.0), (100.0, 200.0, 0.0, 100.0)]
    tiles = [(100.005, 0.0, 225.0, 125.0), (99.995, 0.0, 100.0, 125.0), (200.0, 0.0, 325.0, 125.0)]
    # 99.995 m of the second file; 0.005 m of the first only; none
    assert edge_only(tiles, files) == [False, True, True]


def test_a_tile_touching_only_at_a_corner_line_is_left_out(edge_only):
    files = [(0.0, 100.0, 0.0, 100.0)]
    # overlaps 100 m in x but 0.009 m in y
    assert edge_only([(0.0, 99.991, 125.0, 225.0)], files) == [True]
