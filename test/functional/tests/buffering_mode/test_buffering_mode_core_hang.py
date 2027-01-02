#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import time
from datetime import timedelta

import pytest

from api.cas import casadm, cas_io
from api.cas.cache_config import CacheMode, CleaningPolicy, SeqCutOffPolicy
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from storage_devices.error_device import ErrorDevice
from test_tools.dd import Dd
from test_tools.device_mapper import DmTable
from test_tools.fs_tools import md5sum
from type_def.size import Size, Unit


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_core_hang():
    """
    title: Last close with a hanging core in buffering mode
    description: |
      Write to a core of a WB cache in buffering mode with a session bound, make
      the I/O to the core device hang and close the exported object, then make
      the core device fail the I/O instead. Let the core device recover and
      remove the core.
    pass_criteria:
      - The last close doesn't return while the I/O to the core device hangs
      - The last close returns once the core device fails the I/O
      - The data stays dirty in the cache, and the exported object reads it
      - The removal of the core after the core device recovers flushes the data
        to it
    """
    with TestRun.step("Prepare devices"):
        cache_dev = TestRun.disks["cache"]
        cache_dev.create_partitions([Size(2, Unit.GibiByte)])
        cache_part = cache_dev.partitions[0]
        core_dev = TestRun.disks["core"]
        core_dev.create_partitions([Size(2, Unit.GibiByte)])
        core_part = core_dev.partitions[0]
        error_device = ErrorDevice(
            "buffering_core", core_part, DmTable.error_table(0, core_part.size)
        )
        error_device.suspend_errors()

    with TestRun.step("Start WB cache in buffering mode"):
        cache = casadm.start_cache(
            cache_part, cache_mode=CacheMode.WB, force=True, buffering_mode=True
        )
        core = cache.add_core(error_device)
        cache.set_cleaning_policy(CleaningPolicy.nop)
        core.set_seq_cutoff_policy(SeqCutOffPolicy.never)

    with TestRun.step("Keep the exported object open and bind a session by it"):
        holder = TestRun.executor.run_in_background(f"sleep infinity < {core.path}")
        session = cas_io.start_session(core.path)

    with TestRun.step("Write 256 MiB with the session bound"):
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
                .conv("fsync")
            )
        )
        TestRun.executor.run_expect_success("udevadm settle")
        dirty = core.get_dirty_blocks()
        if dirty.get_value() == 0:
            TestRun.fail("Core holds no dirty data with a session bound")

    with TestRun.step("Make the I/O to the core device hang and close the exported object"):
        error_device.mapper.suspend()
        try:
            TestRun.executor.run_expect_success(f"kill {holder}")
            time.sleep(30)
            close_hangs = TestRun.executor.check_if_process_exists(holder)
        finally:
            error_device.mapper.reload(error_device.table)
            error_device.mapper.resume()
        if not close_hangs:
            TestRun.fail("Last close returned while the I/O to the core device hung")

    with TestRun.step("Check that the last close returns once the core device fails the I/O"):
        TestRun.executor.wait_cmd_finish(holder, timeout=timedelta(minutes=5))
        if TestRun.executor.check_if_process_exists(holder):
            TestRun.fail("Last close didn't return after the core device failed the I/O")

    with TestRun.step("Check that the data stays dirty in the cache"):
        dirty_after = core.get_dirty_blocks()
        if dirty_after != dirty:
            TestRun.fail(f"Dirty data changed from {dirty} to {dirty_after}")

    with TestRun.step("Check that the exported object reads the data written"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input(core.path)
                .output("/tmp/buffering_read")
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
            )
        )
        if md5sum("/tmp/buffering_read") != md5sum("/tmp/buffering_data"):
            TestRun.fail("Exported object doesn't read the data written after a failed last close")

    with TestRun.step("End the session, let the core device recover and remove the core"):
        cas_io.end_session(session)
        error_device.suspend_errors()
        core.remove_core()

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
