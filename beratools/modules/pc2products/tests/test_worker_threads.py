"""Workers are planned with one thread each, and get more only from the memory their tiles leave
(points_per_worker and worker_threads_for in r_scripts_collection.r)."""

import os

import pytest

pytest.importorskip("rpy2")

GB = 1e9
CSF_BYTES = 260  # BYTES_PER_POINT, ground classification


@pytest.fixture(scope="module")
def r():
    from beratools.modules.pc2products import r_common

    r_common.initialize_r()
    script = os.path.join(os.path.dirname(r_common.__file__), "r_scripts_collection.r")
    r_common.r["source"](script)
    env = r_common.robjects.globalenv

    class R:
        def __getattr__(self, name):
            fn = env[name]
            return lambda *args: list(fn(*[float(a) for a in args]))[0]

    return R()


def test_one_worker_on_many_cores_still_has_memory_for_points(r):
    # ASPEN_Central_2026 on 20 cores with 8.7 GB free: counted with 19 threads, one worker had
    # "about 0 million points" and every 3-16 million-point tile was "too large"
    assert r.points_per_worker(8.7 * GB, 1, CSF_BYTES) == pytest.approx((0.6 * 8.7 * GB - 1.6 * GB) / CSF_BYTES)
    assert r.points_per_worker(8.7 * GB, 1, CSF_BYTES) > 13e6


def test_threads_come_from_the_memory_the_largest_tile_leaves(r):
    cores = r.worker_threads(1, 64)
    if cores < 4:
        pytest.skip("needs 4 cores")
    # 5.22 GB share - 1.6 GB fixed - 10 M points x 260 B = 1.02 GB spare: 4 more threads of 0.21 GB
    assert r.worker_threads_for(1, 64, 8.7 * GB, 10e6, CSF_BYTES) == min(cores, 5)


def test_a_tile_filling_the_share_leaves_one_thread(r):
    assert r.worker_threads_for(1, 64, 8.7 * GB, 13.9e6, CSF_BYTES) == 1


def test_a_tile_that_may_not_fit_gets_one_thread(r):
    assert r.worker_threads_for(1, 64, 8.7 * GB, float("inf"), CSF_BYTES) == 1


def test_plenty_of_memory_gives_the_workers_share_of_the_cores(r):
    for workers in (1, 2, 3):
        assert r.worker_threads_for(workers, 64, 1000 * GB, 1e6, CSF_BYTES) == r.worker_threads(workers, 64)
