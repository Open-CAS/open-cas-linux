#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

from datetime import timedelta

import pytest

from api.cas import casadm, cas_io
from api.cas.cache_config import CacheMode, CleaningPolicy, SeqCutOffPolicy
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.dd import Dd
from type_def.size import Size, Unit


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_raw_device():
    """
    title: I/O path session bound by the exported object itself
    description: |
      Bind an I/O path session to a core of a WB cache in buffering mode by its
      exported object, without a filesystem, write to it, take a checkpoint, and
      close the exported object with the session open.
    pass_criteria:
      - Binding a session by a block device that is not an exported object fails
      - Writes with the session bound leave dirty data
      - A checkpoint completes successfully and leaves no dirty data
      - The last close flushes the core and drops its cached data
    """
    with TestRun.step("Prepare devices"):
        cache_dev = TestRun.disks["cache"]
        cache_dev.create_partitions([Size(2, Unit.GibiByte)])
        cache_part = cache_dev.partitions[0]
        core_dev = TestRun.disks["core"]
        core_dev.create_partitions([Size(2, Unit.GibiByte)] * 2)
        core_part = core_dev.partitions[0]
        other_part = core_dev.partitions[1]

    with TestRun.step("Start WB cache in buffering mode"):
        cache = casadm.start_cache(
            cache_part, cache_mode=CacheMode.WB, force=True, buffering_mode=True
        )
        core = cache.add_core(core_part)
        cache.set_cleaning_policy(CleaningPolicy.nop)
        core.set_seq_cutoff_policy(SeqCutOffPolicy.never)

    with TestRun.step("Try to bind a session by a device that is not an exported object"):
        cas_io.install_client()
        output = TestRun.executor.run(
            f"python3 {cas_io.CLIENT_PATH} checkpoint {other_part.path} 0"
        )
        if output.exit_code == 0 or "Operation not supported" not in output.stderr:
            TestRun.fail(f"Unexpected result of the binding: {output}")

    with TestRun.step("Keep the exported object open and bind a session by it"):
        holder = TestRun.executor.run_in_background(f"sleep infinity < {core.path}")
        session = cas_io.start_session(core.path)

    with TestRun.step("Write with the session bound"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/dev/urandom")
                .output(core.path)
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
                .conv("fsync")
            )
        )
        if core.get_dirty_blocks().get_value() == 0:
            TestRun.fail("Core holds no dirty data with a session bound")

    with TestRun.step("Take a checkpoint"):
        result = cas_io.checkpoint(core.path)
        if result != 0:
            TestRun.fail(f"Checkpoint failed: {result}")
        dirty = core.get_dirty_blocks()
        if dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data after the checkpoint: {dirty}")

    with TestRun.step("Write again and close the exported object with the session open"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/dev/urandom")
                .output(core.path)
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
                .conv("fsync")
            )
        )
        if core.get_dirty_blocks().get_value() == 0:
            TestRun.fail("Core holds no dirty data with a session bound")
        TestRun.executor.run_expect_success("udevadm settle")
        TestRun.executor.run_expect_success(f"kill {holder}")
        TestRun.executor.wait_cmd_finish(holder, timeout=timedelta(minutes=10))

    with TestRun.step("Check that the core was flushed and dropped from the cache"):
        dirty = core.get_dirty_blocks()
        if dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data after the last close: {dirty}")
        occupancy = core.get_occupancy()
        if occupancy.get_value() != 0:
            TestRun.fail(f"Cache holds data of the core after the last close: {occupancy}")

    with TestRun.step("End the session and stop cache"):
        cas_io.end_session(session)
        cache.stop()
