#
# Copyright(c) 2022 Intel Corporation
# Copyright(c) 2024 Huawei Technologies Co., Ltd.
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import os
import re
import pytest

from api.cas.cas_packaging import Packages
from api.cas.installer import clean_opencas_repo, rsync_opencas_sources
from core.test_run import TestRun
from test_tools.fs_tools import (
    check_if_regular_file_exists,
    check_if_symlink_exists,
    readlink,
    remove,
)


modules_links_dir = "/lib/modules/$(uname -r)/weak-updates/block/opencas"
modules_names = ["cas_cache.ko"]


@pytest.mark.os_dependent
def test_weak_modules():
    """
    title: Test for weak-modules symlinks handling.
    description: |
      Test if symlinks for CAS modules built for another kABI-compatible kernel
      are properly created in the running kernel's weak-updates directory and
      removed during RPM package install/uninstall.
    pass_criteria:
      - working symlinks for CAS modules are created after installation
      - no broken symlinks are left after uninstallation
    """

    with TestRun.step("Check for supported RPM based OS distribution"):
        distro_id_like = TestRun.executor.run_expect_success(
            "grep -i ID_LIKE /etc/os-release"
        ).stdout

        if not re.search("rhel|fedora", distro_id_like):
            distro_id_like = distro_id_like.split("=")[1].strip("\"'")
            pytest.skip(
                f"OS type - {distro_id_like}: this distribution "
                f"does not support weak-modules mechanism"
            )
            return

    with TestRun.step("Find another kernel with the same kABI to build the modules for"):
        running_kernel = TestRun.executor.run_expect_success("uname -r").stdout.strip()
        kabi_prefix = re.match(r"[^-]+-\d+\.", running_kernel).group()
        kernels = TestRun.executor.run_expect_success(
            "ls /usr/src/kernels | sort -V"
        ).stdout.split()
        flavor = running_kernel.rsplit(".", 1)[-1]
        kernels = [
            k for k in kernels
            if k.startswith(kabi_prefix) and k.rsplit(".", 1)[-1] == flavor and k != running_kernel
        ]
        if not kernels:
            pytest.skip(f"No kernel-devel matching {kabi_prefix}* other than {running_kernel}")
        build_kernel = kernels[-1]

    with TestRun.step(f"Create RPM packages for kernel {build_kernel}"):
        rsync_opencas_sources()
        clean_opencas_repo()

        cas_pkg = Packages([])
        cas_pkg.create(TestRun.usr.working_dir, kernel_version=build_kernel)

    with TestRun.step("Remove any previous installations and cleanup"):
        cas_pkg.uninstall_all_matching("open-cas-linux")
        remove(modules_links_dir, recursive=True, force=True)

    with TestRun.step("Install RPM packages and check for module symlinks"):
        cas_pkg.install()

        missing_links = []
        for module in modules_names:
            module_link = os.path.join(modules_links_dir, module)
            if not check_if_symlink_exists(module_link):
                resolved_path = TestRun.executor.run_expect_success(f"echo {module_link}").stdout
                missing_links.append(resolved_path)

        if missing_links:
            TestRun.fail(
                f"No CAS modules links found in weak-updates directory "
                f"after installation:\n{', '.join(missing_links)}"
            )

        broken_links = []
        for module in modules_names:
            module_link = os.path.join(modules_links_dir, module)
            module_file = readlink(module_link)
            if not check_if_regular_file_exists(module_file):
                resolved_path = TestRun.executor.run_expect_success(f"echo {module_link}").stdout
                broken_links.append(resolved_path)

        if broken_links:
            TestRun.fail(
                f"Broken CAS modules links found in weak-updates directory "
                f"after installation:\n{', '.join(broken_links)}"
            )

    with TestRun.step("Uninstall RPM packages and check if symlinks were removed"):
        cas_pkg.uninstall()

        existing_links = []
        for module in modules_names:
            module_link = os.path.join(modules_links_dir, module)
            if check_if_symlink_exists(module_link):
                resolved_path = TestRun.executor.run_expect_success(f"echo {module_link}").stdout
                existing_links.append(resolved_path)

        if existing_links:
            TestRun.fail(
                f"CAS modules links found in weak-updates directory "
                f"after uninstallation:\n{', '.join(existing_links)}"
            )
