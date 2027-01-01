#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import pytest

from api.cas import casadm
from api.cas.cache_config import CacheMode
from core.test_run import TestRun
from storage_devices.disk import DiskType, DiskTypeSet, DiskTypeLowerThan
from test_tools.fs_tools import Filesystem
from test_tools.os_tools import check_if_user_exists, create_user
from type_def.size import Size, Unit

mount_point = "/mnt/cas_io"
user_name = "user"
group_name = "cas_io"
rule_path = "/etc/udev/rules.d/99-cas-io-test.rules"
script_path = "/tmp/cas_io_input.py"
# Each case prints its name and "ok" or the name of the errno it failed with
script = r"""
import errno
import fcntl
import os
import select
import struct
import sys


def iow(nr, size):
    return (1 << 30) | (size << 16) | (0xCA << 8) | nr


# ENOTSUP is the same number, and which name Python gives depends on its version
errno.errorcode[errno.EOPNOTSUPP] = "EOPNOTSUPP"

CAS_IO_BIND = iow(1, 4)
CAS_IO_CHECKPOINT = iow(2, 4)

exp_obj, core_dev, cas_file, plain_file = sys.argv[1:]
dev = os.open("/dev/cas_io", os.O_RDONLY)
state = {}


def bind(fd):
    return fcntl.ioctl(dev, CAS_IO_BIND, bytearray(struct.pack("i", fd)), True)


def bind_path(path, flags=os.O_RDONLY):
    fd = os.open(path, flags)
    try:
        return bind(fd)
    finally:
        os.close(fd)


def checkpoint(duration):
    return fcntl.ioctl(
        state["session"], CAS_IO_CHECKPOINT, bytearray(struct.pack("I", duration)), True
    )


def start_session():
    state["session"] = bind_path(cas_file)


def request_wait():
    state["request"] = checkpoint(0)
    poll = select.poll()
    poll.register(state["request"], select.POLLIN)
    poll.poll()


def request_read():
    status = os.read(state["request"], 64)
    if struct.unpack("Ii", status) != (1, 0):
        return f"status {struct.unpack('Ii', status)}"


cases = [
    ("bind_closed_fd", lambda: bind(1000)),
    ("bind_negative_fd", lambda: bind(-1)),
    ("bind_null_arg", lambda: fcntl.ioctl(dev, CAS_IO_BIND, 0)),
    ("bind_wrong_size", lambda: fcntl.ioctl(dev, iow(1, 8), bytearray(8), True)),
    ("checkpoint_on_cas_io", lambda: fcntl.ioctl(dev, CAS_IO_CHECKPOINT, bytearray(4), True)),
    ("bind_o_path_exp_obj", lambda: bind_path(exp_obj, os.O_PATH)),
    ("bind_o_path_file", lambda: bind_path(cas_file, os.O_PATH)),
    ("bind_exp_obj", lambda: bind_path(exp_obj)),
    ("bind_core_dev", lambda: bind_path(core_dev)),
    ("bind_file", lambda: bind_path(cas_file)),
    ("bind_dir", lambda: bind_path(os.path.dirname(cas_file), os.O_RDONLY | os.O_DIRECTORY)),
    ("bind_plain_file", lambda: bind_path(plain_file)),
    ("bind_cas_io", lambda: bind_path("/dev/cas_io")),
    ("start_session", start_session),
    ("bind_session_fd", lambda: bind(state["session"])),
    ("session_bind", lambda: fcntl.ioctl(state["session"], CAS_IO_BIND, bytearray(4), True)),
    ("session_null_arg", lambda: fcntl.ioctl(state["session"], CAS_IO_CHECKPOINT, 0)),
    ("checkpoint_duration_over_max", lambda: checkpoint(86401)),
    ("checkpoint_duration_u32_max", lambda: checkpoint(0xFFFFFFFF)),
    ("checkpoint_duration_max", lambda: os.close(checkpoint(86400))),
    ("request_wait", request_wait),
    ("request_short_read", lambda: os.read(state["request"], 4)),
    ("request_read", request_read),
    ("bind_request_fd", lambda: bind(state["request"])),
]

for name, case in cases:
    try:
        result = case()
        print(name, result if isinstance(result, str) else "ok")
    except OSError as e:
        print(name, errno.errorcode[e.errno])
"""

expected = {
    "bind_closed_fd": "EBADF",
    "bind_negative_fd": "EBADF",
    "bind_null_arg": "EFAULT",
    "bind_wrong_size": "ENOTTY",
    "checkpoint_on_cas_io": "ENOTTY",
    "bind_o_path_exp_obj": "EBADF",
    "bind_o_path_file": "EBADF",
    "bind_exp_obj": "ok",
    "bind_core_dev": "EOPNOTSUPP",
    "bind_file": "ok",
    "bind_dir": "ok",
    "bind_plain_file": "EOPNOTSUPP",
    "bind_cas_io": "EOPNOTSUPP",
    "start_session": "ok",
    "bind_session_fd": "EOPNOTSUPP",
    "session_bind": "ENOTTY",
    "session_null_arg": "EFAULT",
    "checkpoint_duration_over_max": "EINVAL",
    "checkpoint_duration_u32_max": "EINVAL",
    "checkpoint_duration_max": "ok",
    "request_wait": "ok",
    "request_short_read": "EINVAL",
    "request_read": "ok",
    "bind_request_fd": "EOPNOTSUPP",
}


@pytest.mark.require_disk("cache", DiskTypeSet([DiskType.nand, DiskType.optane]))
@pytest.mark.require_disk("core", DiskTypeLowerThan("cache"))
def test_security_cas_io_input():
    """
    title: Input handling of /dev/cas_io
    description: |
      Send malformed and unauthorized requests to /dev/cas_io and to its session
      and checkpoint request descriptors, as root and as a non-root user, granted
      access to /dev/cas_io with a udev rule.
    pass_criteria:
      - A non-root user can't open /dev/cas_io until a udev rule grants it
      - Every request fails with the expected error, or succeeds where valid
      - A non-root user can't bind a session through a device it can't open,
        also not through an O_PATH descriptor of it
      - No session is left bound once the processes exit
    """
    with TestRun.step("Prepare devices"):
        cache_dev = TestRun.disks["cache"]
        cache_dev.create_partitions([Size(1, Unit.GibiByte)])
        core_dev = TestRun.disks["core"]
        core_dev.create_partitions([Size(1, Unit.GibiByte)])
        core_part = core_dev.partitions[0]

    with TestRun.step("Start WB cache in buffering mode"):
        cache = casadm.start_cache(
            cache_dev.partitions[0], cache_mode=CacheMode.WB, force=True, buffering_mode=True
        )
        core = cache.add_core(core_part)

    with TestRun.step("Create a filesystem on the exported object and files to bind through"):
        core.create_filesystem(Filesystem.xfs)
        core.mount(mount_point)
        cas_file = f"{mount_point}/file"
        plain_file = "/tmp/cas_io_plain_file"
        TestRun.executor.run_expect_success(
            f"touch {cas_file} {plain_file} && chmod 644 {cas_file} {plain_file}"
        )
        TestRun.executor.run_expect_success(f"cat > {script_path} <<'EOF'{script}EOF")

    with TestRun.step("Add non-root user account"):
        if not check_if_user_exists(user_name):
            create_user(user_name, additional_params=["N", "r", "l"])

    with TestRun.step("Check that the non-root user can't open /dev/cas_io"):
        output = TestRun.executor.run(
            f"sudo -u {user_name} python3 -c 'import os; os.open(\"/dev/cas_io\", os.O_RDONLY)'"
        )
        if output.exit_code == 0 or "PermissionError" not in output.stderr:
            TestRun.fail(f"Non-root user opened /dev/cas_io without a grant: {output.stderr}")

    try:
        with TestRun.step("Grant /dev/cas_io to the non-root user with a udev rule"):
            TestRun.executor.run_expect_success(
                f"groupadd -f {group_name} && usermod -aG {group_name} {user_name}"
            )
            TestRun.executor.run_expect_success(
                f"echo 'KERNEL==\"cas_io\", GROUP=\"{group_name}\", MODE=\"0660\"' > {rule_path}"
                " && udevadm control --reload"
                " && udevadm trigger --settle --name-match=/dev/cas_io"
            )

        for user, prefix in [("root", ""), (user_name, f"sudo -u {user_name} ")]:
            with TestRun.step(f"Send the requests as {user}"):
                output = TestRun.executor.run_expect_success(
                    f"{prefix}python3 {script_path} {core.path} {core_part.path} "
                    f"{cas_file} {plain_file}"
                )
                results = dict(line.split() for line in output.stdout.splitlines())
                expected_for_user = dict(expected)
                if user != "root":
                    expected_for_user["bind_exp_obj"] = "EACCES"
                    expected_for_user["bind_core_dev"] = "EACCES"
                for name, result in expected_for_user.items():
                    if results.get(name) != result:
                        TestRun.LOGGER.error(
                            f"{name} as {user}: expected {result}, got {results.get(name)}"
                        )
    finally:
        with TestRun.step("Remove the udev rule and make /dev/cas_io root only again"):
            TestRun.executor.run_expect_success(
                f"rm -f {rule_path} && udevadm control --reload"
                " && chown root:root /dev/cas_io && chmod 0600 /dev/cas_io"
            )

    with TestRun.step("Check that no session is left bound"):
        core.unmount()
        casadm.remove_core(cache.cache_id, core.core_id)
