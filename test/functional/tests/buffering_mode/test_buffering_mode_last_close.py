#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm, cas_io
from api.cas.cache_config import CacheMode, CleaningPolicy, SeqCutOffPolicy
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.dd import Dd
from test_tools.fs_tools import Filesystem, md5sum
from type_def.size import Size, Unit

mount_point = "/mnt/cas_buffering"


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
@pytest.mark.parametrize("last_close_purge", [True, False])
def test_buffering_mode_last_close(last_close_purge):
    """
    title: Flush and drop of the cached data on the last close in buffering mode
    description: |
      Write files to a filesystem on a core of a WB cache in buffering mode with
      a session bound, unmount it, and check that the unmount flushed the core
      and, with last close purge enabled only, dropped its cached data, then
      mount it again and check the files.
    pass_criteria:
      - After the unmount the core holds no dirty data
      - After the unmount the cache holds no data of the core with last close
        purge enabled, and the data of the files with last close purge disabled
      - The files are intact after mounting again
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
        casadm.set_param_buffering(cache.cache_id, last_close_purge=last_close_purge)

    with TestRun.step("Create a filesystem on the exported object, mount it and bind a session"):
        core.create_filesystem(Filesystem.xfs)
        core.mount(mount_point)
        session = cas_io.start_session(mount_point)

    with TestRun.step("Write files"):
        checksums = {}
        for i in range(4):
            path = f"{mount_point}/file{i}"
            TestRun.executor.run_expect_success(
                str(
                    Dd()
                    .input("/dev/urandom")
                    .output(path)
                    .block_size(Size(1, Unit.MebiByte))
                    .count(128)
                    .oflag("direct")
                )
            )
            checksums[path] = md5sum(path)
        if core.get_dirty_blocks().get_value() == 0:
            TestRun.fail("Core holds no dirty data with a session bound")

    with TestRun.step("Unmount"):
        core.unmount()

    with TestRun.step("Check that the core was flushed"):
        dirty = core.get_dirty_blocks()
        if dirty.get_value() != 0:
            TestRun.fail(f"Core holds dirty data after the unmount: {dirty}")

    with TestRun.step("Check the data of the core in the cache"):
        occupancy = core.get_occupancy()
        if last_close_purge and occupancy.get_value() != 0:
            TestRun.fail(f"Cache holds data of the core after the unmount: {occupancy}")
        if not last_close_purge and occupancy < Size(512, Unit.MebiByte):
            TestRun.fail(f"Cache doesn't hold the files after the unmount: {occupancy}")

    with TestRun.step("End the session"):
        cas_io.end_session(session)

    with TestRun.step("Mount again and check the files"):
        core.mount(mount_point)
        for path, checksum in checksums.items():
            if md5sum(path) != checksum:
                TestRun.fail(f"File {path} differs after mounting again")

    with TestRun.step("Unmount and stop cache"):
        core.unmount()
        cache.stop()
