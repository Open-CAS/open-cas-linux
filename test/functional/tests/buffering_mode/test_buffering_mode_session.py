#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm, cas_io, cli, cli_messages
from api.cas.cache_config import CacheMode, CleaningPolicy, SeqCutOffPolicy
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.dd import Dd
from test_tools.fs_tools import Filesystem
from type_def.size import Size, Unit

mount_point = "/mnt/cas_buffering"


@pytest.mark.parametrize("session_end_flush", [True, False])
@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_session(session_end_flush):
    """
    title: I/O path session in buffering mode
    description: |
      Bind an I/O path session to a core of a WB cache in buffering mode, write
      with it bound, take a checkpoint through /dev/cas_io, and end it, with
      session end flush enabled and disabled.
    pass_criteria:
      - Writes without a session leave no dirty data
      - Writes with a session bound leave dirty data
      - A checkpoint completes successfully and leaves no dirty data
      - Ending the session flushes the dirty data if session end flush is enabled,
        and leaves it if disabled
      - Writes after the session ended leave no new dirty data
    """
    with TestRun.step("Prepare devices"):
        cache_dev = TestRun.disks["cache"]
        cache_dev.create_partitions([Size(4, Unit.GibiByte)])
        cache_part = cache_dev.partitions[0]
        core_dev = TestRun.disks["core"]
        core_dev.create_partitions([Size(4, Unit.GibiByte)])
        core_part = core_dev.partitions[0]

    with TestRun.step("Start WB cache in buffering mode"):
        cache = casadm.start_cache(
            cache_part, cache_mode=CacheMode.WB, force=True, buffering_mode=True
        )
        core = cache.add_core(core_part)
        cache.set_cleaning_policy(CleaningPolicy.nop)
        core.set_seq_cutoff_policy(SeqCutOffPolicy.never)
        casadm.set_param_buffering(cache.cache_id, session_end_flush=session_end_flush)

    with TestRun.step("Create a filesystem on the exported object and mount it"):
        core.create_filesystem(Filesystem.xfs)
        core.mount(mount_point)

    with TestRun.step("Write without a session"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/dev/urandom")
                .output(f"{mount_point}/file0")
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
            )
        )
        dirty = core.get_dirty_blocks()
        if dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data without a session: {dirty}")

    with TestRun.step("Bind a session"):
        session = cas_io.start_session(mount_point)

    with TestRun.step("Write with the session bound"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/dev/urandom")
                .output(f"{mount_point}/file1")
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
            )
        )
        if core.get_dirty_blocks().get_value() == 0:
            TestRun.fail("Core holds no dirty data with a session bound")

    with TestRun.step("Freeze the filesystem and take a checkpoint"):
        TestRun.executor.run_expect_success(f"fsfreeze -f {mount_point}")
        result = cas_io.checkpoint(mount_point)
        if result != 0:
            TestRun.fail(f"Checkpoint failed: {result}")
        dirty = core.get_dirty_blocks()
        if dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data after the checkpoint: {dirty}")
        TestRun.executor.run_expect_success(f"fsfreeze -u {mount_point}")

    with TestRun.step("Write with the session bound"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/dev/urandom")
                .output(f"{mount_point}/file2")
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
            )
        )

    with TestRun.step("Freeze the filesystem and end the session"):
        TestRun.executor.run_expect_success(f"fsfreeze -f {mount_point}")
        dirty_before = core.get_dirty_blocks()
        if dirty_before.get_value() == 0:
            TestRun.fail("Core holds no dirty data with a session bound")
        cas_io.end_session(session)

    with TestRun.step("Check the dirty data after the session end"):
        dirty = core.get_dirty_blocks()
        if session_end_flush and dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data after the session end: {dirty}")
        if not session_end_flush and dirty != dirty_before:
            TestRun.fail(f"Dirty data changed after the session end: {dirty_before} -> {dirty}")
        TestRun.executor.run_expect_success(f"fsfreeze -u {mount_point}")

    with TestRun.step("Write after the session end"):
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/dev/urandom")
                .output(f"{mount_point}/file3")
                .block_size(Size(1, Unit.MebiByte))
                .count(256)
                .oflag("direct")
            )
        )
        dirty_after = core.get_dirty_blocks()
        if dirty_after > dirty:
            TestRun.fail(f"Writes after the session end made data dirty: {dirty} -> {dirty_after}")

    with TestRun.step("Unmount and stop cache"):
        core.unmount()
        cache.stop()


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_session_blocks_removal():
    """
    title: I/O path session blocks removal of its core
    description: |
      Unmount the filesystem under an open I/O path session, and check that the
      core can't be removed, nor the cache stopped, until the session ends.
    pass_criteria:
      - The filesystem can be unmounted with the session open
      - Unmount leaves no dirty data
      - Core removal and cache stop are refused with the session open
      - Core removal and cache stop succeed after the session ended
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

    with TestRun.step("Create a filesystem on the exported object and mount it"):
        core.create_filesystem(Filesystem.xfs)
        core.mount(mount_point)

    with TestRun.step("Bind a session and write"):
        session = cas_io.start_session(mount_point)
        TestRun.executor.run_expect_success(
            str(
                Dd()
                .input("/dev/urandom")
                .output(f"{mount_point}/file")
                .block_size(Size(1, Unit.MebiByte))
                .count(64)
                .oflag("direct")
            )
        )

    with TestRun.step("Unmount the filesystem with the session open"):
        core.unmount()
        dirty = core.get_dirty_blocks()
        if dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data after unmount: {dirty}")

    with TestRun.step("Try to remove the core"):
        output = TestRun.executor.run(
            cli.remove_core_cmd(cache_id=str(cache.cache_id), core_id=str(core.core_id))
        )
        if output.exit_code == 0:
            TestRun.fail("Core with a session open was removed")
        cli_messages.check_stderr_msg(output, cli_messages.remove_mounted_core_kernel)

    with TestRun.step("Try to stop the cache"):
        output = TestRun.executor.run(cli.stop_cmd(cache_id=str(cache.cache_id)))
        if output.exit_code == 0:
            TestRun.fail("Cache with a session open was stopped")
        cli_messages.check_stderr_msg(output, cli_messages.stop_cache_mounted_core_kernel)

    with TestRun.step("End the session"):
        cas_io.end_session(session)

    with TestRun.step("Remove the core and stop cache"):
        core.remove_core()
        cache.stop()
