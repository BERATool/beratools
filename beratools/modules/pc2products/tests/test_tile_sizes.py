"""Very dense data is cut into 50 or 25 m tiles (TILE_SIZES and plan_blocks in r_scripts_collection.r)."""

import os

import pytest

pytest.importorskip("rpy2")

# One 500 m block of even density on a 50 m grid, at a density that puts a buffered tile of
# `area` m² (20 m buffer) at one worker's budget, planned for one worker.
PLAN = """
function(area) {
    free_mem <- 16e9
    budget <- points_per_worker(free_mem, 1)
    counts <- matrix(budget / area * 50^2, 10, 10)
    g <- matrix(0, 11, 11)
    g[-1, -1] <- counts
    for (i in 2:11) g[i, ] <- g[i, ] + g[i - 1, ]
    for (j in 2:11) g[, j] <- g[, j] + g[, j - 1]
    attr(g, "xmin") <- 0
    attr(g, "ymin") <- 0
    attr(g, "cell") <- 50
    p <- plan_blocks(g, 1, free_mem, 20)
    list(size = p$blocks$size, fits = p$fits)
}
"""


@pytest.fixture(scope="module")
def plan():
    from beratools.modules.pc2products import r_common

    r_common.initialize_r()
    script = os.path.join(os.path.dirname(r_common.__file__), "r_scripts_collection.r")
    r_common.r["source"](script)
    f = r_common.r(PLAN)

    def call(area):
        result = f(float(area))
        return float(result.rx2("size")[0]), bool(result.rx2("fits")[0])

    return call


@pytest.mark.parametrize(("area", "size"), [
    (25000, 100),  # a 100 m tile reads 140 x 140 = 19,600 m²
    (12000, 50),   # a 50 m tile reads 90 x 90 = 8,100 m²
    (5000, 25),    # a 25 m tile reads 65 x 65 = 4,225 m²
])
def test_dense_data_gets_the_largest_size_that_fits(plan, area, size):
    assert plan(area) == (size, True)


def test_data_too_dense_for_25_m_tiles_does_not_fit(plan):
    assert plan(3000) == (25, False)
