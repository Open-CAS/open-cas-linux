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
@pytest.mark.parametrize("last_close_purge", [True, False])
def test_buffering_mode_last_close_core_write(last_close_purge):
    """
    title: Write to the core device behind the cache between opens in buffering mode
    description: |
      Write data through the exported object of a core of a cache in buffering
      mode, close it, overwrite the data on the core device directly, bypassing
      the cache, and read the exported object again.
    pass_criteria:
      - With last close purge enabled the exported object reads the data written
        to the core device
      - With last close purge disabled the cache keeps the data written through
        the exported object, and the exported object reads it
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
        casadm.set_param_buffering(cache.cache_id, last_close_purge=last_close_purge)

    with TestRun.step("Prepare two 256 MiB data sets"):
        for path in ["/tmp/buffering_cached", "/tmp/buffering_core"]:
            TestRun.executor.run_expect_success(
                str(
                    Dd()
                    .input("/dev/urandom")
                    .output(path)
                    .block_size(Size(1, Unit.MebiByte))
                    .count(256)
                    .iflag("fullblock")
                )
            )

    with TestRun.step("Write the first data set to the exported object and close it"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/tmp/buffering_cached")
                .output(core.path)
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
            )
        )
        TestRun.executor.run_expect_success("udevadm settle")

    with TestRun.step("Check the data of the core in the cache"):
        occupancy = core.get_occupancy()
        if last_close_purge and occupancy.get_value() != 0:
            TestRun.fail(f"Cache holds data of the core after the last close: {occupancy}")
        if not last_close_purge and occupancy < Size(256, Unit.MebiByte):
            TestRun.fail(f"Cache doesn't hold the data after the last close: {occupancy}")

    with TestRun.step("Write the second data set to the core device, bypassing the cache"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/tmp/buffering_core")
                .output(core_part.path)
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
                .conv("fsync")
            )
        )
        TestRun.executor.run_expect_success("udevadm settle")

    with TestRun.step("Read the exported object"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input(core.path)
                .output("/tmp/buffering_read")
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
            )
        )
        read = md5sum("/tmp/buffering_read")
        expected = "/tmp/buffering_core" if last_close_purge else "/tmp/buffering_cached"
        if read != md5sum(expected):
            TestRun.fail(f"The exported object doesn't read the data of {expected}")

    with TestRun.step("Stop cache"):
        cache.stop()
