"""The memory limit a PC2Products tool sets for itself and its R workers (r_common.memory_limit_bytes)."""

import os

import pytest

from beratools.modules.pc2products.r_common import MIN_MEMORY_HEADROOM, memory_limit_bytes

GB = 1e9


def test_plenty_of_free_ram_gives_80_percent_of_it_on_top_of_the_process():
    limit, may_page = memory_limit_bytes(0.5 * GB, 20 * GB, 40 * GB)
    assert limit == pytest.approx(0.5 * GB + 16 * GB)
    assert not may_page


def test_little_free_ram_gives_the_minimum_where_the_pagefile_has_room():
    # the laptop that had 0.9 GB free: 0.7 GB stopped lidR loading with "memory exhausted"
    limit, may_page = memory_limit_bytes(0.5 * GB, 0.9 * GB, 10 * GB)
    assert limit == pytest.approx(0.5 * GB + MIN_MEMORY_HEADROOM)
    assert may_page


def test_the_minimum_never_exceeds_the_free_commit_memory():
    limit, may_page = memory_limit_bytes(0.5 * GB, 0.9 * GB, 2 * GB)
    assert limit == pytest.approx(0.5 * GB + 0.8 * 2 * GB)
    assert may_page


def test_no_commit_room_leaves_80_percent_of_the_free_ram():
    limit, may_page = memory_limit_bytes(0.5 * GB, 0.9 * GB, 0)
    assert limit == pytest.approx(0.5 * GB + 0.8 * 0.9 * GB)
    assert not may_page


@pytest.mark.skipif(os.name != "nt", reason="the commit memory is read on Windows only")
def test_available_commit_is_read():
    import psutil

    from beratools.modules.pc2products.r_common import _available_commit

    # Not compared with the free RAM: memory programs have committed but not touched yet counts
    # against commit but not RAM, so the free commit can be the smaller (9.0 vs 10.7 GB here)
    assert 0 < _available_commit() < psutil.virtual_memory().total + psutil.swap_memory().total + 1e9
