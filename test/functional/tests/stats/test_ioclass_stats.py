#
# Copyright(c) 2019-2021 Intel Corporation
# Copyright(c) 2024-2025 Huawei Technologies Co., Ltd.
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import random

import pytest

from api.cas import casadm
from api.cas import ioclass_config
from api.cas.cache_config import CleaningPolicy, CacheMode, CacheLineSize
from api.cas.casadm import StatsFilter
from api.cas.cli_messages import (
    check_stderr_msg,
    get_stats_ioclass_id_not_configured,
    get_stats_ioclass_id_out_of_range
)
from api.cas.statistics import (
    RequestStats,
    BlockStats,
    PrefetchStats,
    get_stats_dict
)
from connection.utils.output import CmdException
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.fs_tools import Filesystem
from test_tools.os_tools import sync
from test_tools.udev import Udev
from test_utils.filesystem.file import File
from type_def.size import Size, Unit

IoClass = ioclass_config.IoClass

mountpoint = "/tmp/cas1-1"
cache_id = 1

config_stats_ioclass = [
    "IO class ID",
    "IO class name",
    "Eviction priority",
    "Max size"
]

usage_stats_ioclass = [
    "Occupancy [4KiB Blocks]",
    "Occupancy [%]",
    "Clean [4KiB Blocks]",
    "Clean [%]",
    "Dirty [4KiB Blocks]",
    "Dirty [%]"
]

request_stats = [
    "Read hits [Requests]",
    "Read hits [%]",
    "Read deferred [Requests]",
    "Read deferred [%]",
    "Read partial misses [Requests]",
    "Read partial misses [%]",
    "Read full misses [Requests]",
    "Read full misses [%]",
    "Read total [Requests]",
    "Read total [%]",
    "Write hits [Requests]",
    "Write hits [%]",
    "Write deferred [Requests]",
    "Write deferred [%]",
    "Write partial misses [Requests]",
    "Write partial misses [%]",
    "Write full misses [Requests]",
    "Write full misses [%]",
    "Write total [Requests]",
    "Write total [%]",
    "Pass-Through reads [Requests]",
    "Pass-Through reads [%]",
    "Pass-Through writes [Requests]",
    "Pass-Through writes [%]",
    "Serviced requests [Requests]",
    "Serviced requests [%]",
    "Prefetch: readahead [Requests]",
    "Prefetch: readahead [%]",
    "Cleaner [Requests]",
    "Cleaner [%]",
    "User requests [Requests]",
    "User requests [%]",
    "Total requests [Requests]",
    "Total requests [%]"
]

block_stats = [
    "Reads from core [4KiB Blocks]",
    "Reads from core [%]",
    "Writes to core [4KiB Blocks]",
    "Writes to core [%]",
    "Total to/from core [4KiB Blocks]",
    "Total to/from core [%]",
    "Reads from cache [4KiB Blocks]",
    "Reads from cache [%]",
    "Writes to cache [4KiB Blocks]",
    "Writes to cache [%]",
    "Total to/from cache [4KiB Blocks]",
    "Total to/from cache [%]",
    "Reads from exported object [4KiB Blocks]",
    "Reads from exported object [%]",
    "Writes to exported object [4KiB Blocks]",
    "Writes to exported object [%]",
    "Total to/from exported object [4KiB Blocks]",
    "Total to/from exported object [%]",
    "Prefetch reads from core [4KiB Blocks]",
    "Prefetch reads from core [%]",
    "Prefetch writes to cache [4KiB Blocks]",
    "Prefetch writes to cache [%]",
    "Cleaner reads from cache [4KiB Blocks]",
    "Cleaner reads from cache [%]",
    "Cleaner writes to core [4KiB Blocks]",
    "Cleaner writes to core [%]"
]

prefetch_stats = [
    "readahead: reads from core [4KiB Blocks]",
    "readahead: reads from core [%]",
    "readahead: writes to cache [4KiB Blocks]",
    "readahead: writes to cache [%]",
    "readahead: claimed by cache read (used) [4KiB Blocks]",
    "readahead: claimed by cache read (used) [%]",
    "readahead: claimed by pass-through [4KiB Blocks]",
    "readahead: claimed by pass-through [%]",
    "readahead: claimed by partial miss [4KiB Blocks]",
    "readahead: claimed by partial miss [%]",
    "readahead: claimed by write [4KiB Blocks]",
    "readahead: claimed by write [%]",
    "readahead: claimed before data landed [4KiB Blocks]",
    "readahead: claimed before data landed [%]",
    "readahead: evicted unclaimed [4KiB Blocks]",
    "readahead: evicted unclaimed [%]",
    "readahead: outstanding [4KiB Blocks]",
    "readahead: outstanding [%]",
    "readahead: demand blocks displaced [4KiB Blocks]",
    "readahead: demand blocks displaced [%]",
    "readahead: used coverage [4KiB Blocks]",
    "readahead: used coverage [%]",
    "readahead: predicted coverage [4KiB Blocks]",
    "readahead: predicted coverage [%]",
    "readahead: read amplification [4KiB Blocks]",
    "readahead: read amplification [%]",
    "region: reads from core [4KiB Blocks]",
    "region: reads from core [%]",
    "region: writes to cache [4KiB Blocks]",
    "region: writes to cache [%]",
    "region: claimed by cache read (used) [4KiB Blocks]",
    "region: claimed by cache read (used) [%]",
    "region: claimed by pass-through [4KiB Blocks]",
    "region: claimed by pass-through [%]",
    "region: claimed by partial miss [4KiB Blocks]",
    "region: claimed by partial miss [%]",
    "region: claimed by write [4KiB Blocks]",
    "region: claimed by write [%]",
    "region: claimed before data landed [4KiB Blocks]",
    "region: claimed before data landed [%]",
    "region: evicted unclaimed [4KiB Blocks]",
    "region: evicted unclaimed [%]",
    "region: outstanding [4KiB Blocks]",
    "region: outstanding [%]",
    "region: demand blocks displaced [4KiB Blocks]",
    "region: demand blocks displaced [%]",
    "region: used coverage [4KiB Blocks]",
    "region: used coverage [%]",
    "region: predicted coverage [4KiB Blocks]",
    "region: predicted coverage [%]",
    "region: read amplification [4KiB Blocks]",
    "region: read amplification [%]",
    "total: reads from core [4KiB Blocks]",
    "total: reads from core [%]",
    "total: writes to cache [4KiB Blocks]",
    "total: writes to cache [%]",
    "total: claimed by cache read (used) [4KiB Blocks]",
    "total: claimed by cache read (used) [%]",
    "total: claimed by pass-through [4KiB Blocks]",
    "total: claimed by pass-through [%]",
    "total: claimed by partial miss [4KiB Blocks]",
    "total: claimed by partial miss [%]",
    "total: claimed by write [4KiB Blocks]",
    "total: claimed by write [%]",
    "total: claimed before data landed [4KiB Blocks]",
    "total: claimed before data landed [%]",
    "total: evicted unclaimed [4KiB Blocks]",
    "total: evicted unclaimed [%]",
    "total: outstanding [4KiB Blocks]",
    "total: outstanding [%]",
    "total: demand blocks displaced [4KiB Blocks]",
    "total: demand blocks displaced [%]",
    "total: used coverage [4KiB Blocks]",
    "total: used coverage [%]",
    "total: predicted coverage [4KiB Blocks]",
    "total: predicted coverage [%]",
    "total: read amplification [4KiB Blocks]",
    "total: read amplification [%]",
]

@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane, DiskType.nand]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
@pytest.mark.parametrize("random_cls", [random.choice(list(CacheLineSize))])
def test_ioclass_stats_basic(random_cls):
    """
        title: Basic test for retrieving IO class statistics.
        description: |
          Check if statistics are retrieved only for configured IO classes.
        pass_criteria:
          - Statistics are retrieved for configured IO classes.
          - Error is displayed when retrieving statistics for non-configured IO class.
          - Error is displayed when retrieving statistics for out of range IO class id.
    """

    min_ioclass_id = 11
    max_ioclass_id = 21

    with TestRun.step("Test prepare"):
        prepare(random_cls)

    with TestRun.step("Prepare IO class config file"):
        ioclass_list = []
        for class_id in range(min_ioclass_id, max_ioclass_id):
            ioclass_list.append(IoClass(
                class_id=class_id,
                rule=f"file_size:le:{4096 * class_id}&done",
                priority=22
            ))
        IoClass.save_list_to_config_file(ioclass_list, True)

    with TestRun.step("Load IO class config file"):
        casadm.load_io_classes(cache_id, file=ioclass_config.default_config_file_path)

    with TestRun.step("Try retrieving IO class stats for all allowed id values "
                      "and one out of range id"):
        default_ids = [io_class.id for io_class in IoClass.default_list()]
        for class_id in range(ioclass_config.MAX_IO_CLASS_ID + 2):
            out_of_range = " out of range" if class_id > ioclass_config.MAX_IO_CLASS_ID else ""
            with TestRun.group(f"Checking{out_of_range} IO class id {class_id}..."):
                expected = (
                    class_id in default_ids
                    or class_id in range(min_ioclass_id, max_ioclass_id)
                )
                try:
                    casadm.print_statistics(
                        cache_id=cache_id,
                        io_class_id=class_id,
                        io_class=True)
                    if not expected:
                        TestRun.LOGGER.error(
                            f"Stats retrieved for not configured IO class {class_id}")
                except CmdException as e:
                    if expected:
                        TestRun.LOGGER.error(f"Stats not retrieved for IO class id: {class_id}")
                    elif class_id <= ioclass_config.MAX_IO_CLASS_ID:
                        if not check_stderr_msg(e.output, get_stats_ioclass_id_not_configured):
                            TestRun.LOGGER.error(
                                f"Wrong message for unused IO class id: {class_id}")
                    elif not check_stderr_msg(e.output, get_stats_ioclass_id_out_of_range):
                        TestRun.LOGGER.error(
                            f"Wrong message for out of range IO class id: {class_id}")


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane, DiskType.nand]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
@pytest.mark.parametrize("random_cls", [random.choice(list(CacheLineSize))])
def test_ioclass_stats_sum(random_cls):
    """
        title: Test for sum of IO class statistics.
        description: |
          Check if statistics for configured IO classes sum up to cache/core statistics.
        pass_criteria:
          - Per class cache IO class statistics sum up to cache statistics.
          - Per class core IO class statistics sum up to core statistics.
    """

    min_ioclass_id = 1
    max_ioclass_id = 11
    file_size_base = Unit.Blocks4096.value

    with TestRun.step("Test prepare"):
        caches, cores = prepare(random_cls)
        cache, core = caches[0], cores[0]
        # Include mandatory io classes: 0 and the prefetch ones
        ioclass_id_list = (
            [
                0,
                ioclass_config.PREFETCH_READAHEAD_IO_CLASS_ID,
                ioclass_config.PREFETCH_REGION_IO_CLASS_ID,
            ]
            + list(range(min_ioclass_id, max_ioclass_id))
        )

    with TestRun.step("Prepare IO class config file"):
        ioclass_list = []
        for class_id in range(min_ioclass_id, max_ioclass_id):
            ioclass_list.append(IoClass(
                class_id=class_id,
                rule=f"file_size:le:{file_size_base * class_id}&done",
                priority=22
            ))
        IoClass.save_list_to_config_file(ioclass_list, True)

    with TestRun.step("Load IO class config file"):
        cache.load_io_class(ioclass_config.default_config_file_path)

    with TestRun.step("Generate files with particular sizes in temporary folder"):
        files_list = []
        for class_id in range(min_ioclass_id, max_ioclass_id):
            path = f"/tmp/test_file_{file_size_base * class_id}"
            File.create_file(path)
            f = File(path)
            f.padding(Size(file_size_base * class_id, Unit.Byte))
            files_list.append(f)

    with TestRun.step("Copy files to mounted core"):
        core.mount(mountpoint)
        for f in files_list:
            TestRun.LOGGER.info(f"Copying file {f.name} to mounted core")
            f.copy(mountpoint)
            sync()
        # To prevent stats pollution by filesystem requests, umount core device
        # after files are copied
        core.unmount()
        sync()

    with TestRun.step("Accumulate IO class statistics"):
        occupancy = Size.zero()
        dirty = Size.zero()
        request_stats = RequestStats.zero()
        block_stats = BlockStats.zero()
        prefetch_stats = PrefetchStats.zero()
        for ioclass_id in ioclass_id_list:
            ioclass_stats = cache.get_io_class_statistics(
                stat_filter=[
                    StatsFilter.usage,
                    StatsFilter.req,
                    StatsFilter.blk,
                    StatsFilter.pf,
                ],
                io_class_id=ioclass_id,
            )
            occupancy += ioclass_stats.usage_stats.occupancy
            dirty += ioclass_stats.usage_stats.dirty
            request_stats += ioclass_stats.request_stats
            block_stats += ioclass_stats.block_stats
            prefetch_stats += ioclass_stats.prefetch_stats

    with TestRun.step("Check if per class cache IO class statistics sum up to cache statistics"):
        cache_stats = cache.get_statistics(
            stat_filter=[
                StatsFilter.usage,
                StatsFilter.req,
                StatsFilter.blk,
                StatsFilter.pf,
            ]
        )
        if occupancy != cache_stats.usage_stats.occupancy:
            TestRun.LOGGER.error("Occupancy diverged for cache!")
        if dirty != cache_stats.usage_stats.dirty:
            TestRun.LOGGER.error("Dirty diverged for cache!")
        if request_stats != cache_stats.request_stats:
            TestRun.LOGGER.error("Request statistics diverged for cache!\n")
        if block_stats != cache_stats.block_stats:
            TestRun.LOGGER.error("Block statistics diverged for cache!\n")
        if prefetch_stats != cache_stats.prefetch_stats:
            TestRun.LOGGER.error("Prefetch statistics diverged for cache!\n")

    with TestRun.step("Check if per class core IO class statistics sum up to core statistics"):
        core_stats = core.get_statistics(
            stat_filter=[
                StatsFilter.usage,
                StatsFilter.req,
                StatsFilter.blk,
                StatsFilter.pf,
            ]
        )
        if occupancy != core_stats.usage_stats.occupancy:
            TestRun.LOGGER.error("Occupancy diverged for core!")
        if dirty != core_stats.usage_stats.dirty:
            TestRun.LOGGER.error("Dirty diverged for core!")
        if request_stats != core_stats.request_stats:
            TestRun.LOGGER.error("Request statistics diverged for core!\n")
        if block_stats != core_stats.block_stats:
            TestRun.LOGGER.error("Block statistics diverged for core!\n")
        if prefetch_stats != core_stats.prefetch_stats:
            TestRun.LOGGER.error("Prefetch statistics diverged for core!\n")

    with TestRun.step("Test cleanup"):
        for f in files_list:
            f.remove()


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane, DiskType.nand]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
@pytest.mark.parametrize(
        "stat_filter",
        [StatsFilter.usage, StatsFilter.conf, StatsFilter.req, StatsFilter.blk,
         StatsFilter.pf])
@pytest.mark.parametrize("random_cls", [random.choice(list(CacheLineSize))])
def test_ioclass_stats_sections_cache(stat_filter, random_cls):
    """
        title: Test for cache/core IO class statistics sections.
        description: |
            Check if IO class statistics sections for cache/core print all required entries and
            no additional ones.
        pass_criteria:
          - Section statistics contain all required entries.
          - Section statistics do not contain any additional entries.
    """
    with TestRun.step("Test prepare"):
        caches, cores = prepare(random_cls, cache_count=4, cores_per_cache=1)

    with TestRun.group("Default IO class config statistics"):
        for cache in caches:
            with TestRun.step(f"Cache {cache.cache_id}"):
                statistics = get_stats_dict(
                        filter=[stat_filter], cache_id=cache.cache_id, io_class_id=0)
                validate_statistics(statistics, stat_filter)

    with TestRun.step("Load random IO class configuration for each cache"):
        io_class_ids = {}
        for cache in caches:
            random_list = IoClass.generate_random_ioclass_list(ioclass_config.MAX_IO_CLASS_ID + 1)
            IoClass.save_list_to_config_file(random_list, add_default_rule=False)
            cache.load_io_class(ioclass_config.default_config_file_path)
            io_class_ids[cache.cache_id] = [io_class.id for io_class in random_list]

    with TestRun.group("Random IO class config statistics"):
        for cache in caches:
            with TestRun.step(f"Cache {cache.cache_id}"):
                for class_id in io_class_ids[cache.cache_id]:
                    statistics = get_stats_dict(
                            filter=[stat_filter], cache_id=cache.cache_id, io_class_id=class_id)
                    validate_statistics(statistics, stat_filter)


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane, DiskType.nand]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
@pytest.mark.parametrize("stat_filter", [StatsFilter.req, StatsFilter.usage, StatsFilter.conf,
                                         StatsFilter.blk, StatsFilter.pf])
@pytest.mark.parametrize("random_cls", [random.choice(list(CacheLineSize))])
def test_ioclass_stats_sections_core(stat_filter, random_cls):
    """
        title: Test for cache/core IO class statistics sections.
        description: |
            Check if IO class statistics sections for cache/core print all required entries and
            no additional ones.
        pass_criteria:
          - Section statistics contain all required entries.
          - Section statistics do not contain any additional entries.
    """
    with TestRun.step("Test prepare"):
        caches, cores = prepare(random_cls, cache_count=4, cores_per_cache=3)

    with TestRun.group("Default IO class config statistics"):
        for cache in caches:
            for core in cache.get_cores():
                with TestRun.step(f"Core {core.cache_id}-{core.core_id}"):
                    statistics = get_stats_dict(
                            [stat_filter], core.cache_id, core.core_id, 0)
                    validate_statistics(statistics, stat_filter)

    with TestRun.step("Load random IO class configuration for each cache"):
        io_class_ids = {}
        for cache in caches:
            random_list = IoClass.generate_random_ioclass_list(ioclass_config.MAX_IO_CLASS_ID + 1)
            IoClass.save_list_to_config_file(random_list, add_default_rule=False)
            cache.load_io_class(ioclass_config.default_config_file_path)
            io_class_ids[cache.cache_id] = [io_class.id for io_class in random_list]

    with TestRun.group("Random IO class config statistics"):
        for cache in caches:
            for core in cache.get_cores():
                with TestRun.step(f"Core {core.cache_id}-{core.core_id}"):
                    for class_id in io_class_ids[cache.cache_id]:
                        statistics = get_stats_dict(
                                [stat_filter], core.cache_id, core.core_id, class_id)
                        validate_statistics(statistics, stat_filter)


def get_checked_statistics(stat_filter: StatsFilter):
    if stat_filter == StatsFilter.conf:
        return config_stats_ioclass
    if stat_filter == StatsFilter.usage:
        return usage_stats_ioclass
    if stat_filter == StatsFilter.req:
        return request_stats
    if stat_filter == StatsFilter.blk:
        return block_stats
    if stat_filter == StatsFilter.pf:
        return prefetch_stats


def validate_statistics(statistics: dict, stat_filter: StatsFilter):
    for stat_name in get_checked_statistics(stat_filter):
        if stat_name not in statistics.keys():
            TestRun.LOGGER.error(f"Value for {stat_name} not displayed in output")
        else:
            del statistics[stat_name]
    if len(statistics.keys()):
        TestRun.LOGGER.error(f"Additional statistics found: {', '.join(statistics.keys())}")


def prepare(random_cls, cache_count=1, cores_per_cache=1):
    cache_modes = [CacheMode.WT, CacheMode.WB, CacheMode.WA, CacheMode.WO]
    ioclass_config.remove_ioclass_config()

    cache_device = TestRun.disks['cache']
    core_device = TestRun.disks['core']

    cache_device.create_partitions([Size(500, Unit.MebiByte)] * cache_count)
    core_device.create_partitions([Size(2, Unit.GibiByte)] * cache_count * cores_per_cache)

    cache_devices = cache_device.partitions
    core_devices = core_device.partitions
    for core_device in core_devices:
        core_device.create_filesystem(Filesystem.ext4)

    Udev.disable()
    caches, cores = [], []
    for i, cache_device in enumerate(cache_devices):
        TestRun.LOGGER.info(f"Starting cache on {cache_device.path}")
        cache = casadm.start_cache(cache_device,
                                   force=True,
                                   cache_mode=cache_modes[i],
                                   cache_line_size=random_cls)
        caches.append(cache)
        TestRun.LOGGER.info("Setting cleaning policy to NOP")
        cache.set_cleaning_policy(CleaningPolicy.nop)
        for core_device in core_devices[i * cores_per_cache:(i + 1) * cores_per_cache]:
            TestRun.LOGGER.info(
                f"Adding core device {core_device.path} to cache {cache.cache_id}")
            core = cache.add_core(core_dev=core_device)
            core.reset_counters()
            cores.append(core)

    TestRun.executor.run_expect_success(f"mkdir -p {mountpoint}")

    return caches, cores
