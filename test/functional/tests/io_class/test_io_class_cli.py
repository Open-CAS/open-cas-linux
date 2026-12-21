#
# Copyright(c) 2019-2022 Intel Corporation
# Copyright(c) 2024-2025 Huawei Technologies Co., Ltd.
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm, ioclass_config
from api.cas.cache_config import CacheMode
from api.cas.casadm_params import OutputFormat
from api.cas.ioclass_config import IoClass
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.fs_tools import read_file, remove
from type_def.size import Size, Unit

ioclass_config_path = "/tmp/opencas_ioclass.conf"


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane, DiskType.nand]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_io_class_export_configuration():
    """
    title: Export IO class configuration to a file
    description: |
        Test CAS ability to create a properly formatted file with current IO class configuration
    pass_criteria:
     - CAS default IO class configuration contains unclassified and prefetch classes only
     - CAS properly imports previously exported configuration
    """
    cache_mode = CacheMode.WB

    with TestRun.LOGGER.step("Test prepare"):
        cache, core = prepare(cache_mode)
        saved_config_path = "/tmp/opencas_saved.conf"
        default_list = IoClass.default_list()

    with TestRun.LOGGER.step("Check IO class configuration (should contain only default classes)"):
        csv = casadm.list_io_classes(cache.cache_id, OutputFormat.csv).stdout
        if not IoClass.compare_ioclass_lists(IoClass.csv_to_list(csv), default_list):
            TestRun.LOGGER.error(
                "Default configuration does not match expected\n"
                f"Current:\n{csv}\n"
                f"Expected:{IoClass.list_to_csv(default_list)}"
            )

    with TestRun.LOGGER.step(
        f"Create and load random configuration file for up to "
        f"{ioclass_config.MAX_IO_CLASS_ID + 1} IO classes "
        f"with random names, allocation and priority values"
    ):
        random_list = IoClass.generate_random_ioclass_list(
            ioclass_config.MAX_IO_CLASS_ID + 1
        )
        IoClass.save_list_to_config_file(random_list, ioclass_config_path=ioclass_config_path)
        casadm.load_io_classes(cache.cache_id, ioclass_config_path)

    with TestRun.LOGGER.step(
        "Display and export IO class configuration - displayed configuration "
        "should be the same as created"
    ):
        TestRun.executor.run(
            f"{casadm.list_io_classes_cmd(str(cache.cache_id), OutputFormat.csv.name)}"
            f" > {saved_config_path}"
        )
        csv = read_file(saved_config_path)
        if not IoClass.compare_ioclass_lists(IoClass.csv_to_list(csv), random_list):
            TestRun.LOGGER.error(
                "Exported configuration does not match expected\n"
                f"Current:\n{csv}\n"
                f"Expected:{IoClass.list_to_csv(random_list)}"
            )

    with TestRun.LOGGER.step("Stop Open CAS"):
        casadm.stop_cache(cache.cache_id)

    with TestRun.LOGGER.step("Start cache and add core"):
        cache = casadm.start_cache(cache.cache_device, force=True)
        casadm.add_core(cache, core.core_device)

    with TestRun.LOGGER.step("Check IO class configuration (should contain only default classes)"):
        csv = casadm.list_io_classes(cache.cache_id, OutputFormat.csv).stdout
        if not IoClass.compare_ioclass_lists(IoClass.csv_to_list(csv), default_list):
            TestRun.LOGGER.error(
                "Default configuration does not match expected\n"
                f"Current:\n{csv}\n"
                f"Expected:{IoClass.list_to_csv(default_list)}"
            )

    with TestRun.LOGGER.step(
        f"Load exported configuration file for "
        f"{ioclass_config.MAX_IO_CLASS_ID + 1} IO classes"
    ):
        casadm.load_io_classes(cache.cache_id, saved_config_path)

    with TestRun.LOGGER.step("Display IO class configuration - should be the same as created"):
        csv = casadm.list_io_classes(cache.cache_id, OutputFormat.csv).stdout
        if not IoClass.compare_ioclass_lists(IoClass.csv_to_list(csv), random_list):
            TestRun.LOGGER.error(
                "Exported configuration does not match expected\n"
                f"Current:\n{csv}\n"
                f"Expected:{IoClass.list_to_csv(random_list)}"
            )

    with TestRun.LOGGER.step("Test cleanup"):
        remove(saved_config_path)


def prepare(cache_mode: CacheMode = None):
    ioclass_config.remove_ioclass_config(ioclass_config_path)
    cache_device = TestRun.disks["cache"]
    core_device = TestRun.disks["core"]

    cache_device.create_partitions([Size(150, Unit.MebiByte)])
    core_device.create_partitions([Size(300, Unit.MebiByte)])

    cache_device = cache_device.partitions[0]
    core_device = core_device.partitions[0]

    TestRun.LOGGER.info("Starting cache")
    cache = casadm.start_cache(cache_device, cache_mode=cache_mode, force=True)
    TestRun.LOGGER.info("Adding core device")
    core = casadm.add_core(cache, core_dev=core_device)

    return cache, core
