#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

from datetime import timedelta

import pytest

from api.cas import casadm, casadm_parser, cas_io
from api.cas.cache_config import CacheMode, CleaningPolicy, SeqCutOffPolicy
from api.cas.core_config import CoreStatus
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from storage_devices.error_device import ErrorDevice
from test_tools.dd import Dd
from test_tools.device_mapper import DmTable
from test_tools.fs_tools import md5sum
from type_def.size import Size, Unit


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_core_error_session_end():
    """
    title: Session end with a failing core in buffering mode
    description: |
      Write to a core of a WB cache in buffering mode with a session bound, make
      the core device fail all I/O and end the session, then let the core device
      recover and close the exported object.
    pass_criteria:
      - The session ends although its flush fails
      - The data stays dirty in the cache after the session end
      - The statistics of the core show the flush error of the session end, and
        its status is Flush error
      - The last close after the core device recovers flushes the data
      - The statistics of the core show no flush error after it, and its status
        is Active
      - The data on the core device is the data written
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
        dirty = core.get_dirty_blocks()
        if dirty.get_value() == 0:
            TestRun.fail("Core holds no dirty data with a session bound")

    with TestRun.step("Make the core device fail all I/O and end the session"):
        error_device.resume_errors()
        cas_io.end_session(session)

    with TestRun.step("Check that the data stays dirty in the cache"):
        dirty_after = core.get_dirty_blocks()
        if dirty_after != dirty:
            TestRun.fail(f"Dirty data changed from {dirty} to {dirty_after}")

    with TestRun.step("Check that the core shows the flush error of the session end"):
        flush_error = core.get_statistics().config_stats.flush_error
        if not flush_error.endswith("(session end)"):
            TestRun.fail(f"Wrong flush error after a failed session end: {flush_error}")
        status = casadm_parser.get_cas_devices_dict()["cores"][(cache.cache_id, core.core_id)]
        if status["status"] != CoreStatus.flush_error:
            TestRun.fail(f"Wrong core status after a failed session end: {status['status']}")

    with TestRun.step("Let the core device recover and close the exported object"):
        error_device.suspend_errors()
        TestRun.executor.run_expect_success(f"kill {holder}")
        TestRun.executor.wait_cmd_finish(holder, timeout=timedelta(minutes=10))
        dirty = core.get_dirty_blocks()
        if dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data after the last close: {dirty}")
        flush_error = core.get_statistics().config_stats.flush_error
        if flush_error != "-":
            TestRun.fail(f"Flush error still shown after the last close: {flush_error}")
        status = casadm_parser.get_cas_devices_dict()["cores"][(cache.cache_id, core.core_id)]
        if status["status"] != CoreStatus.active:
            TestRun.fail(f"Wrong core status after the last close: {status['status']}")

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
