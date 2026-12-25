#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm, cli, cli_messages
from api.cas.cache_config import CacheMode, CacheStatus
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from type_def.size import Size, Unit


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_buffering_mode_refused_ops():
    """
    title: Operations refused in buffering mode
    description: |
      Check that disconnecting a cache in buffering mode, with any flags, and
      detaching its cache device are refused, and that the cache keeps running.
    pass_criteria:
      - Disconnect is refused with and without --no-flush and --pass-through
      - Detach is refused
      - The cache keeps running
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
        cache.add_core(core_part)

    for pass_through, no_flush in [(False, False), (False, True), (True, False)]:
        with TestRun.step(
            f"Try to disconnect the cache (pass-through: {pass_through}, no flush: {no_flush})"
        ):
            output = TestRun.executor.run(
                cli.script_disconnect_cache_cmd(
                    str(cache.cache_id), pass_through=pass_through, no_flush=no_flush
                )
            )
            if output.exit_code == 0:
                TestRun.fail("Disconnect of a cache in buffering mode succeeded")
            cli_messages.check_stderr_msg(
                output, cli_messages.operation_forbidden_in_buffering_mode
            )

    with TestRun.step("Try to detach the cache device"):
        output = TestRun.executor.run(cli.detach_cache_cmd(str(cache.cache_id)))
        if output.exit_code == 0:
            TestRun.fail("Detach of a cache in buffering mode succeeded")
        cli_messages.check_stderr_msg(output, cli_messages.operation_forbidden_in_buffering_mode)

    with TestRun.step("Check that the cache is running"):
        if cache.get_status() != CacheStatus.running:
            TestRun.fail(f"Cache status is {cache.get_status()}")

    with TestRun.step("Stop cache"):
        cache.stop()
