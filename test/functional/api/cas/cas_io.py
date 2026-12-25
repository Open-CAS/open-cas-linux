#
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

from datetime import timedelta

from core.test_run import TestRun

# Client of /dev/cas_io (modules/include/cas_io.h), run on the DUT
CLIENT_PATH = "/tmp/cas_io_client.py"
CLIENT = r'''
import fcntl
import os
import select
import signal
import struct
import sys

# _IOW(0xCA, nr, struct of 4 bytes)
CAS_IO_BIND = (1 << 30) | (4 << 16) | (0xCA << 8) | 1
CAS_IO_CHECKPOINT = (1 << 30) | (4 << 16) | (0xCA << 8) | 2


def bind(path):
    dev = os.open("/dev/cas_io", os.O_RDONLY)
    fd = os.open(path, os.O_RDONLY)
    session = fcntl.ioctl(dev, CAS_IO_BIND, bytearray(struct.pack("i", fd)), True)
    os.close(fd)
    os.close(dev)
    return session


def checkpoint(session, duration):
    req = fcntl.ioctl(session, CAS_IO_CHECKPOINT, bytearray(struct.pack("I", duration)), True)
    poll = select.poll()
    poll.register(req, select.POLLIN)
    poll.poll()
    done, result = struct.unpack("Ii", os.read(req, 8))
    os.close(req)
    return result


session = bind(sys.argv[2])
if sys.argv[1] == "session":
    print("bound", flush=True)
    signal.pause()
elif sys.argv[1] == "checkpoint":
    print(checkpoint(session, int(sys.argv[3])), flush=True)
'''


def install_client():
    TestRun.executor.run_expect_success(f"cat > {CLIENT_PATH} <<'EOF'{CLIENT}EOF")


def start_session(path: str) -> int:
    """Bind a session to the core whose exported object is path, or is under the
    filesystem of path, held by a process until end_session(); returns the pid
    of the process"""
    install_client()
    log = "/tmp/cas_io_session.log"
    pid = TestRun.executor.run_in_background(
        f"python3 {CLIENT_PATH} session {path}",
        stdout_redirect_path=log,
        stderr_redirect_path=f"{log}.err",
    )
    TestRun.executor.run_expect_success(
        f"timeout 10 sh -c 'until grep -q bound {log}; do sleep 0.1; done'"
    )
    return pid


def end_session(pid: int):
    """End the session; returns once the process holding it has exited, so after
    the session end flush"""
    TestRun.executor.run_expect_success(f"kill {pid}")
    TestRun.executor.wait_cmd_finish(pid, timeout=timedelta(minutes=10))


def checkpoint(path: str, duration: int = 0) -> int:
    """Checkpoint of the core whose exported object is path, or is under the
    filesystem of path, through a session of its own; returns the result (0 or
    -errno)"""
    install_client()
    output = TestRun.executor.run_expect_success(
        f"python3 {CLIENT_PATH} checkpoint {path} {duration}"
    )
    return int(output.stdout.strip())
