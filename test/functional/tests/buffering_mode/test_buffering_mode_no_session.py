#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm
from api.cas.cache_config import CacheMode, CleaningPolicy, SeqCutOffPolicy
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.dd import Dd
from test_tools.fs_tools import md5sum
from type_def.size import Size, Unit


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_no_session():
    """
    title: Writes in buffering mode without a session
    description: |
      Write to a core of a WB cache in buffering mode with no I/O path session
      bound to it, first to fresh data, then over it, and check that the data is
      written through to the core device.
    pass_criteria:
      - The core holds no dirty data
      - The data on the core device is the data written
    """
    with TestRun.step("Prepare devices"):
        cache_dev = TestRun.disks["cache"]
        cache_dev.create_partitions([Size(2, Unit.GibiByte)])
        cache_part = cache_dev.partitions[0]
        core_dev = TestRun.disks["core"]
        core_dev.create_partitions([Size(2, Unit.GibiByte)])
        core_part = core_dev.partitions[0]

    with TestRun.step("Start WB cache in buffering mode"):
        cache = casadm.start_cache(
            cache_part, cache_mode=CacheMode.WB, force=True, buffering_mode=True
        )
        core = cache.add_core(core_part)
        cache.set_cleaning_policy(CleaningPolicy.nop)
        core.set_seq_cutoff_policy(SeqCutOffPolicy.never)

    for i in range(2):
        with TestRun.step(f"Write 256 MiB to the exported object (pass {i + 1})"):
            TestRun.executor.run_expect_success(
                str(
                    Dd()
                    .input("/dev/urandom")
                    .output("/tmp/buffering_data")
                    .block_size(Size(1, Unit.MebiByte))
                    .count(256)
                    .iflag("fullblock")
                )
            )
            TestRun.executor.run_expect_success(
                str(
                    Dd()
                    .input("/tmp/buffering_data")
                    .output(core.path)
                    .block_size(Size(1, Unit.MebiByte))
                    .count(256)
                    .oflag("direct")
                )
            )

        with TestRun.step("Check that the core holds no dirty data"):
            dirty = core.get_dirty_blocks()
            if dirty.get_value() != 0:
                TestRun.fail(f"Core holds dirty data without a session: {dirty}")

        with TestRun.step("Check the data on the core device"):
            TestRun.executor.run_expect_success(
                str(
                    Dd()
                    .input(core_part.path)
                    .output("/tmp/buffering_core")
                    .block_size(Size(1, Unit.MebiByte))
                    .count(256)
                    .iflag("direct")
                )
            )
            if md5sum("/tmp/buffering_core") != md5sum("/tmp/buffering_data"):
                TestRun.fail("Data on the core device differs from the data written")

    with TestRun.step("Stop cache"):
        cache.stop()
