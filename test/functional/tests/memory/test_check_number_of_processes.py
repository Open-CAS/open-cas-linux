#
# Copyright(c) 2020-2022 Intel Corporation
# Copyright(c) 2024-2025 Huawei Technologies Co., Ltd.
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.os_tools import get_number_of_processes
from type_def.size import Size, Unit

cleaning_threads_expected = 1
management_thread_expected = 1
fill_threads_expected = 0


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane, DiskType.nand]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_check_number_of_processes():
    """
        title: Check the number of processes created by CAS.
        description: |
          For created CAS device check number of IO threads, cleaning threads, management threads,
           fill threads.
        pass_criteria:
          - Successful CAS creation.
          - Successful validation of each thread number.
    """
    with TestRun.step("Prepare CAS device."):
        cache_disk = TestRun.disks['cache']
        cache_disk.create_partitions([Size(2, Unit.GibiByte)])
        cache_dev = cache_disk.partitions[0]

        core_disk = TestRun.disks['core']
        core_disk.create_partitions([Size(2, Unit.GibiByte)])
        core_dev = core_disk.partitions[0]

        cache = casadm.start_cache(cache_dev, force=True)
        cache.add_core(core_dev)

    with TestRun.step("Check number of IO threads."):
        possible = TestRun.executor.run_expect_success(
            "cat /sys/devices/system/cpu/possible"
        ).stdout
        number_of_possible_cpus = sum(
            int(last or first) - int(first) + 1
            for first, _, last in (r.partition("-") for r in possible.strip().split(","))
        )
        io_threads_actual = get_number_of_processes("cas_io")

        validate_threads_number("IO threads", io_threads_actual, number_of_possible_cpus)

    with TestRun.step("Check number of cleaning threads."):
        cleaning_threads_actual = get_number_of_processes("cas_cl")

        validate_threads_number("cleaning threads", cleaning_threads_actual,
                                cleaning_threads_expected)

    with TestRun.step("Check number of management threads."):
        management_threads_actual = get_number_of_processes("cas_mngt")

        validate_threads_number("management threads", management_threads_actual,
                                management_thread_expected)

    with TestRun.step("Check number of fill threads."):
        fill_threads_actual = get_number_of_processes("cas_wb")
        validate_threads_number("fill threads", fill_threads_actual, fill_threads_expected)


def validate_threads_number(threads_name, threads_number, threads_expected):
    if threads_number == threads_expected:
        TestRun.LOGGER.info(f"Number of {threads_name} correct.")
    else:
        TestRun.LOGGER.error(f"Number of {threads_name} incorrect. Actual: {threads_number}, "
                             f"expected: {threads_expected}.")
