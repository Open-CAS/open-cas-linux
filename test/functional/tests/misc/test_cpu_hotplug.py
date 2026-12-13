#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import random
import time
from datetime import timedelta

import pytest

from api.cas import casadm
from api.cas.cache_config import CacheMode
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.fio.fio import Fio
from test_tools.fio.fio_param import IoEngine, ReadWrite, VerifyMethod
from test_tools.os_tools import get_number_of_processes
from type_def.size import Size, Unit

region_size = Size(256, Unit.MebiByte)
job_size = Size(1, Unit.GibiByte)


def parse_cpu_list(cpu_list):
    cpus = []
    for cpu_range in cpu_list.strip().split(","):
        first, _, last = cpu_range.partition("-")
        cpus.extend(range(int(first), int(last or first) + 1))
    return cpus


def set_cpus_online(cpus, online):
    for cpu in cpus:
        TestRun.executor.run_expect_success(
            f"echo {int(online)} > /sys/devices/system/cpu/cpu{cpu}/online"
        )


@pytest.fixture
def all_cpus_online():
    present = TestRun.executor.run_expect_success("cat /sys/devices/system/cpu/present").stdout
    hotpluggable = [
        cpu for cpu in parse_cpu_list(present)
        if TestRun.executor.run(f"test -e /sys/devices/system/cpu/cpu{cpu}/online").exit_code == 0
    ]
    set_cpus_online(hotpluggable, True)
    yield hotpluggable
    set_cpus_online(hotpluggable, True)


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane, DiskType.nand]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_start_cache_with_offline_cpus(all_cpus_online):
    """
    title: Start cache with some CPUs offline.
    description: |
        Start cache while some CPUs are offline, so that the IDs of the online CPUs are not
        contiguous. Run I/O from each online CPU, then bring the offline CPUs online and run
        I/O from them on the running cache.
    pass_criteria:
      - Cache starts with an IO thread for each possible CPU.
      - Data written from each CPU is read back correctly.
      - Cache stops after the CPUs were brought online.
    """
    if len(all_cpus_online) < 2:
        pytest.skip("At least two hotpluggable CPUs are needed")

    with TestRun.step("Prepare devices"):
        cache_disk = TestRun.disks["cache"]
        cache_disk.create_partitions([Size(2, Unit.GibiByte)])
        core_disk = TestRun.disks["core"]
        core_disk.create_partitions([region_size * (max(all_cpus_online) + 1)])

    with TestRun.step("Take the lower half of the hotpluggable CPUs offline"):
        offline_cpus = all_cpus_online[:len(all_cpus_online) // 2]
        set_cpus_online(offline_cpus, False)
        online = TestRun.executor.run_expect_success("cat /sys/devices/system/cpu/online").stdout
        online_cpus = parse_cpu_list(online)
        TestRun.LOGGER.info(f"Online CPUs: {online}")

    with TestRun.step("Start cache and add core"):
        cache = casadm.start_cache(cache_disk.partitions[0], CacheMode.WB, force=True)
        core = cache.add_core(core_disk.partitions[0])

    with TestRun.step("Check that there is an IO thread for each possible CPU"):
        possible = TestRun.executor.run_expect_success(
            "cat /sys/devices/system/cpu/possible"
        ).stdout
        io_threads = get_number_of_processes("cas_io")
        if io_threads != len(parse_cpu_list(possible)):
            TestRun.LOGGER.error(
                f"Number of IO threads: {io_threads}, possible CPUs: {possible}"
            )

    for cpus, state in [(online_cpus, "online"), (offline_cpus, "brought online")]:
        if state == "brought online":
            with TestRun.step("Bring the offline CPUs online"):
                set_cpus_online(offline_cpus, True)

        for cpu in cpus:
            with TestRun.step(f"Write and verify data from CPU {cpu} ({state})"):
                fio = (
                    Fio()
                    .create_command()
                    .io_engine(IoEngine.libaio)
                    .read_write(ReadWrite.randwrite)
                    .block_size(Size(4, Unit.KibiByte))
                    .io_depth(16)
                    .direct()
                    .verify(VerifyMethod.md5)
                    .do_verify()
                    .verify_fatal()
                    .cpus_allowed([str(cpu)])
                    .offset(region_size * cpu)
                    .size(region_size)
                    .target(core.path)
                )
                fio_errors = fio.run()[0].total_errors()
                if fio_errors != 0:
                    TestRun.LOGGER.error(f"Fio errors on CPU {cpu}: {fio_errors}")

    with TestRun.step("Flush and stop cache"):
        cache.flush_cache()
        cache.stop()


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeSet([DiskType.nand]))
def test_cpu_hotplug_during_io(all_cpus_online):
    """
    title: Take CPUs offline and online during I/O.
    description: |
        Run verified I/O on a cache while repeatedly taking CPUs offline and online, switching
        the cache mode and flushing the cache.
    pass_criteria:
      - No I/O or verification errors.
      - Cache mode change and flush succeed while CPUs change state.
      - Cache stops with CPUs offline.
    """
    if len(all_cpus_online) < 2:
        pytest.skip("At least two hotpluggable CPUs are needed")

    with TestRun.step("Prepare devices"):
        cache_disk = TestRun.disks["cache"]
        cache_disk.create_partitions([Size(2, Unit.GibiByte)])
        core_disk = TestRun.disks["core"]
        core_disk.create_partitions([job_size * len(all_cpus_online)])

    with TestRun.step("Start cache and add core"):
        cache = casadm.start_cache(cache_disk.partitions[0], CacheMode.WB, force=True)
        core = cache.add_core(core_disk.partitions[0])

    with TestRun.step("Run verified random I/O in background"):
        fio = (
            Fio()
            .create_command()
            .io_engine(IoEngine.libaio)
            .read_write(ReadWrite.randrw)
            .block_size(Size(4, Unit.KibiByte))
            .io_depth(32)
            .set_param("rate_iops", 500)
            .direct()
            .verify(VerifyMethod.md5)
            .verify_backlog(512)
            .verify_fatal()
            .time_based()
            .run_time(timedelta(minutes=5))
        )
        for job in range(len(all_cpus_online)):
            fio.add_job().target(core.path).offset(job_size * job).size(job_size)
        fio_pid = fio.run_in_background()
        time.sleep(5)

    with TestRun.step("Take CPUs offline and online, flush and switch cache mode during I/O"):
        cycles = 0
        while TestRun.executor.check_if_process_exists(fio_pid):
            cpus = random.sample(all_cpus_online, random.randint(1, len(all_cpus_online) - 1))
            set_cpus_online(cpus, False)
            cache.set_cache_mode(CacheMode.WT, flush=False)
            cache.flush_cache()
            cache.set_cache_mode(CacheMode.WB)
            set_cpus_online(cpus, True)
            cycles += 1
        TestRun.LOGGER.info(f"Hotplug cycles: {cycles}")

    with TestRun.step("Check fio result"):
        fio_output = TestRun.executor.run(f"cat {fio.fio.fio_file}")
        fio_errors = fio.get_results(fio_output.stdout)[0].total_errors()
        if fio_errors != 0:
            TestRun.fail(f"Fio errors: {fio_errors}")

    with TestRun.step("Stop cache with CPUs offline"):
        set_cpus_online(all_cpus_online[:len(all_cpus_online) // 2], False)
        cache.stop()
