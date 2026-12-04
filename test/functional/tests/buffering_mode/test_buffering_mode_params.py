#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm, cli
from api.cas.casadm_parser import get_buffering_parameters
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet
from type_def.size import Size, Unit


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
def test_buffering_mode_params():
    """
    title: Buffering mode parameters
    description: |
      Set the buffering mode parameters of a cache in buffering mode to valid
      and invalid values.
    pass_criteria:
      - Valid values are set and read back
      - Invalid values are refused and leave the parameters unchanged
    """
    with TestRun.step("Prepare cache device"):
        cache_dev = TestRun.disks["cache"]
        cache_dev.create_partitions([Size(2, Unit.GibiByte)])
        cache_part = cache_dev.partitions[0]

    with TestRun.step("Start cache in buffering mode"):
        cache = casadm.start_cache(cache_part, force=True, buffering_mode=True)

    for session_end_flush, last_close_purge, checkpoint_target, checkpoint_order in [
        (False, True, 1, "spread"),
        (True, False, 100, "sequential"),
        (False, False, 50, "spread"),
    ]:
        with TestRun.step(
            f"Set session end flush {session_end_flush}, last close purge "
            f"{last_close_purge}, checkpoint target {checkpoint_target} and "
            f"checkpoint order {checkpoint_order}"
        ):
            casadm.set_param_buffering(
                cache.cache_id,
                session_end_flush=session_end_flush,
                last_close_purge=last_close_purge,
                checkpoint_target=checkpoint_target,
                checkpoint_order=checkpoint_order,
            )
            params = get_buffering_parameters(cache.cache_id)
            if params != (
                session_end_flush, last_close_purge, checkpoint_target, checkpoint_order
            ):
                TestRun.fail(f"Unexpected buffering parameters: {params}")

    for session_end_flush, last_close_purge, checkpoint_target, checkpoint_order in [
        ("on", None, None, None),
        (None, "on", None, None),
        (None, None, "0", None),
        (None, None, "101", None),
        (None, None, None, "random"),
    ]:
        with TestRun.step(
            f"Try to set session end flush {session_end_flush}, last close purge "
            f"{last_close_purge}, checkpoint target {checkpoint_target} and "
            f"checkpoint order {checkpoint_order}"
        ):
            output = TestRun.executor.run(
                cli.set_param_buffering_cmd(
                    str(cache.cache_id),
                    session_end_flush=session_end_flush,
                    last_close_purge=last_close_purge,
                    checkpoint_target=checkpoint_target,
                    checkpoint_order=checkpoint_order,
                )
            )
            if output.exit_code == 0:
                TestRun.fail("Invalid buffering parameter was accepted")
            params = get_buffering_parameters(cache.cache_id)
            if params != (False, False, 50, "spread"):
                TestRun.fail(f"Buffering parameters changed: {params}")

    with TestRun.step("Stop cache"):
        cache.stop()
