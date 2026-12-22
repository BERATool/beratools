"""The laz option of Normalize, and the check that stops a run mixing LAS and LAZ outputs."""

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


@pytest.fixture(scope="module")
def las_folder(r, tmp_path_factory):
    """One 60 x 60 m file: ground (class 2) at Z = 100 every metre, and points 3 m above it."""
    folder = tmp_path_factory.mktemp("in")
    r(f"""
    local({{
        suppressMessages(library(lidR))
        set.seed(1)
        g <- expand.grid(X = seq(0.5, 59.5, 1), Y = seq(0.5, 59.5, 1))
        v <- expand.grid(X = seq(0.25, 59.75, 1), Y = seq(0.25, 59.75, 1))
        pts <- rbind(data.frame(g, Z = 100, Classification = 2L), data.frame(v, Z = 103, Classification = 1L))
        pts$Z <- pts$Z + runif(nrow(pts), 0, 0.1)
        writeLAS(LAS(pts, header = LASheader(pts)), "{(folder / 'a.las').as_posix()}")
    }})
    """)
    return folder


def _normalize(las_folder, out, **kw):
    from beratools.modules.pc2products.rpy_normalized_PC import rpy_normalized_PC

    rpy_normalized_PC(in_las_folder=str(las_folder), out_folder=str(out), style="tin", processes=1, **kw)


def test_normalize_writes_laz_that_keeps_zref_and_resumes(r, las_folder, tmp_path, capsys):
    out = tmp_path / "norm"
    _normalize(las_folder, out, laz=True)
    files = sorted(p.name for p in out.iterdir() if p.suffix.lower() in (".las", ".laz"))
    assert files and all(f.startswith("n_") and f.endswith(".laz") for f in files)

    check = r["las_file_normalization"](str(out / files[0]))
    assert list(check.rx2("normalized"))[0] is True
    assert list(check.rx2("by"))[0] == "Zref"

    capsys.readouterr()
    _normalize(las_folder, out, laz=True, skip_existing=True)
    assert "none is left to process" in capsys.readouterr().out


def test_normalize_stops_on_outputs_in_the_other_format(las_folder, tmp_path):
    from rpy2.rinterface_lib.embedded import RRuntimeError

    out = tmp_path / "norm"
    _normalize(las_folder, out, laz=True)
    with pytest.raises(RRuntimeError, match=r"already holds 1 \.laz output\(s\) of an earlier run, such as n_.*\.laz, "
                                            r"and this run writes \.las"):
        _normalize(las_folder, out, laz=False)
    # nothing was written in the other format
    assert not list(out.glob("*.las"))


@pytest.mark.parametrize("laz, files, stops", [
    (False, ["320800_5631850.laz"], True),      # a Tile output in the other format
    (True, ["320800_5631850.las"], True),
    (False, ["320800_5631850.las"], False),     # the same format: resumed or overwritten as before
    (False, ["tiles.csv", "notes.laz", "n_1_2.laz"], False),  # not Tile outputs
])
def test_check_output_format(r, tmp_path, laz, files, stops):
    from rpy2.rinterface_lib.embedded import RRuntimeError

    for f in files:
        (tmp_path / f).write_bytes(b"")
    call = lambda: r["check_output_format"](tmp_path.as_posix(), "^-?[0-9.]+_-?[0-9.]+", laz)  # noqa: E731
    if stops:
        with pytest.raises(RRuntimeError, match="the next tool would read both"):
            call()
    else:
        call()


def test_csf_writes_laz_and_stops_on_las_outputs(las_folder, tmp_path):
    from rpy2.rinterface_lib.embedded import RRuntimeError

    from beratools.modules.pc2products.rpy_gnd_csf import rpy_gnd_csf

    out = tmp_path / "csf"
    out.mkdir()
    rpy_gnd_csf(in_las_folder=str(las_folder), out_folder=str(out), processes=1, laz=True)
    assert [p.name for p in out.glob("*.la[sz]")] == ["a_csfgnd_upto50cm_cloth100cm_soft.laz"]
    with pytest.raises(RRuntimeError, match=r"already holds 1 \.laz output"):
        rpy_gnd_csf(in_las_folder=str(las_folder), out_folder=str(out), processes=1)
    # outputs of other parameters are other tiles, so they don't stop the run
    rpy_gnd_csf(in_las_folder=str(las_folder), out_folder=str(out), processes=1, rigidness=3)
    assert sorted(p.name for p in out.glob("*.la[sz]")) == ["a_csfgnd_upto50cm_cloth100cm_hard.las",
                                                           "a_csfgnd_upto50cm_cloth100cm_soft.laz"]


def test_tile_stops_on_tiles_in_the_other_format(las_folder, tmp_path):
    from rpy2.rinterface_lib.embedded import RRuntimeError

    from beratools.modules.pc2products.rpy_lidar_tile import rpy_lidar_tile

    out = tmp_path / "tiles"
    rpy_lidar_tile(in_las_folder=str(las_folder), out_folder=str(out), processes=1)
    assert list(out.glob("*.las")) and not list(out.glob("*.laz"))
    with pytest.raises(RRuntimeError, match=r"\.las output\(s\) of an earlier run.*this run writes \.laz"):
        rpy_lidar_tile(in_las_folder=str(las_folder), out_folder=str(out), processes=1, laz=True)
