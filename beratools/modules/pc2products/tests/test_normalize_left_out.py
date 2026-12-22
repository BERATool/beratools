"""Normalize names the tiles it leaves out, and sums them up (normalize_tiles, report_left_out_tiles)."""

import os

import pytest

pytest.importorskip("rpy2")


@pytest.fixture(scope="module")
def r():
    from beratools.modules.pc2products import r_common

    r_common.initialize_r()
    script = os.path.join(os.path.dirname(r_common.__file__), "r_scripts_collection.r")
    r_common.r["source"](script)
    return r_common.r


def test_a_tile_without_ground_in_its_buffer_is_named_and_summed_up(r, tmp_path):
    # Ground (class 2) under x 0-100 only, other points (class 1) over x 0-200, y 0-50, 1 per m2.
    # With 50 m tiles and a 5 m buffer, the tile at x 150-200 reads x 145-200: no ground there.
    # The tile at x 100-150 reads x 95-155, whose 5 m of ground let it be normalized.
    src = tmp_path / "in"
    out = tmp_path / "out"
    src.mkdir()
    out.mkdir()
    lines = r(f"""
    local({{
        suppressMessages(library(lidR))
        set.seed(1)
        g <- expand.grid(X = seq(0.5, 99.5, 1), Y = seq(0.5, 49.5, 1))
        v <- expand.grid(X = seq(0.25, 199.75, 1), Y = seq(0.25, 49.75, 1))
        pts <- rbind(data.frame(g, Z = 0, Classification = 2L), data.frame(v, Z = 3, Classification = 1L))
        pts$Z <- pts$Z + runif(nrow(pts), 0, 0.1)
        las <- LAS(pts, header = LASheader(pts))
        writeLAS(las, "{(src / 'a.las').as_posix()}")
        ctg <- readLAScatalog("{src.as_posix()}")
        opt_progress(ctg) <- FALSE
        opt_chunk_size(ctg) <- 50
        opt_chunk_buffer(ctg) <- 5
        opt_chunk_alignment(ctg) <- c(0, 0)
        opt_output_files(ctg) <- "{out.as_posix()}/n_{{XLEFT}}_{{YBOTTOM}}"
        out <- capture.output(catalog_run(ctg, function(ctg) normalize_tiles(ctg, tin())))
        c(out, capture.output(report_left_out_tiles(5)))
    }})
    """)
    text = "\n".join(lines)
    written = sorted(p.name for p in out.iterdir())

    # the tile is named by the output it would have had, with its own points, not its buffer's
    assert "n_150_0" not in " ".join(written) and "n_100_0.las" in written
    assert "Left out tile n_150_0 (read from a.las): its 2500 point(s) can't be normalized from the 0 ground point(s) within its 5 m buffer" in text
    assert "Warning! 1 tile(s) were left out, so 2,500 point(s) are missing from the output: n_150_0." in text
    assert "larger buffer" in text


def test_no_summary_when_every_tile_is_normalized(r):
    r("tile_run$warned <- character(0)")
    assert list(r("capture.output(report_left_out_tiles(30))")) == []
