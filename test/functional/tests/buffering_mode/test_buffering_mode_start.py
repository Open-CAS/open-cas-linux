#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm, cli, cli_messages
from api.cas.casadm_parser import get_buffering_parameters
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from type_def.size import Size, Unit


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_start():
    """
    title: Start of a cache in buffering mode
    description: |
      Start a cache with and without buffering mode and check that the mode is
      reported, that the buffering parameters are available only in buffering
      mode, and that a cache in buffering mode can't be loaded.
    pass_criteria:
      - Buffering mode is reported in the cache statistics
      - Buffering parameters have the default values in buffering mode
      - Getting buffering parameters of a cache not in buffering mode fails
      - Loading a cache in buffering mode fails
    """
    with TestRun.step("Prepare devices"):
        cache_dev = TestRun.disks["cache"]
        cache_dev.create_partitions([Size(2, Unit.GibiByte)])
        cache_part = cache_dev.partitions[0]
        core_dev = TestRun.disks["core"]
        core_dev.create_partitions([Size(2, Unit.GibiByte)])
        core_part = core_dev.partitions[0]

    with TestRun.step("Start cache in buffering mode"):
        cache = casadm.start_cache(cache_part, force=True, buffering_mode=True)
        cache.add_core(core_part)

    with TestRun.step("Check that buffering mode is reported"):
        if not cache.get_statistics().config_stats.buffering_mode:
            TestRun.fail("Buffering mode is not reported for the cache")

    with TestRun.step("Check default buffering parameters"):
        params = get_buffering_parameters(cache.cache_id)
        if params != (True, True, 90, "sequential"):
            TestRun.fail(f"Unexpected buffering parameters: {params}")

    with TestRun.step("Stop cache"):
        cache.stop()

    with TestRun.step("Try to load the cache"):
        output = TestRun.executor.run(cli.load_cmd(cache_part.path))
        if output.exit_code == 0:
            TestRun.fail("Cache in buffering mode was loaded")

    with TestRun.step("Try to load a cache with buffering mode"):
        output = TestRun.executor.run(
            cli.start_cmd(cache_part.path, load=True, buffering_mode=True)
        )
        if output.exit_code == 0:
            TestRun.fail("Load with buffering mode succeeded")
        cli_messages.check_stderr_msg(output, cli_messages.load_and_force)

    with TestRun.step("Start cache without buffering mode"):
        cache = casadm.start_cache(cache_part, force=True)

    with TestRun.step("Check that buffering mode is not reported"):
        if cache.get_statistics().config_stats.buffering_mode:
            TestRun.fail("Buffering mode is reported for the cache")

    with TestRun.step("Try to get buffering parameters"):
        output = TestRun.executor.run(cli.get_param_buffering_cmd(str(cache.cache_id)))
        if output.exit_code == 0:
            TestRun.fail("Getting buffering parameters succeeded")
        cli_messages.check_stderr_msg(output, cli_messages.cache_not_in_buffering_mode)

    with TestRun.step("Stop cache"):
        cache.stop()
