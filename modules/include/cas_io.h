/*
 * Copyright(c) 2026 Unvertical
 * SPDX-License-Identifier: BSD-3-Clause
 */

#ifndef __CAS_IO_H__
#define __CAS_IO_H__

/*
 * I/O path interface of Open CAS for buffering mode.
 */

#include <linux/ioctl.h>
#include <linux/types.h>

#define CAS_IO_DEVICE "/dev/cas_io"

/*
 * Bind a checkpoint session to an OpenCAS core.
 * A cache in buffering mode holds dirty data for given core only
 * while at least one session is bound to it. If no session is bound
 * to a core, every write to this core is written through, regardless
 * of cache mode setting in cache or ioclass config.
 *
 * A session turns the write through off for every application using the
 * core, so /dev/cas_io is accessible to root only. An administrator can
 * grant it to an application trusted with that, e.g. with a udev rule:
 * KERNEL=="cas_io", GROUP="<group>", MODE="0660".
 *
 * The dirty data gets to the core in the order of addresses, not in the
 * order it was written, and what isn't checkpointed is lost when the host
 * crashes. With a filesystem on the core, its metadata has to be written
 * through (e.g. an I/O class "metadata&done" in wt cache mode), or a crash can
 * damage the filesystem; this covers ext3, ext4 and XFS. The data of files
 * written since the last checkpoint can still be missing after a crash, or
 * read as what its blocks held before: the application has to recover it,
 * e.g. a database from its WAL, which has to be written through as well.
 *
 * The core is identified by file descriptor of either the core exported
 * object bdev or a file/directory on the filesystem mounted on top of
 * exported object (similar to how syncfs() identifies the filesystem).
 *
 * CAS_IO_BIND on /dev/cas_io returns a new file descriptor of the session
 * (O_CLOEXEC); /dev/cas_io can be closed right after. The session ends when
 * the descriptor is closed, also when the process exits. Once the last
 * session of the core ends, the core goes back to writing through, and, if
 * session end flush is enabled for the cache (the default), the close
 * returns only after the data the core holds dirty is flushed.
 *
 * The session is bound to the core exported object, not to the filesystem:
 * the filesystem can be unmounted with the session open, but the core
 * can't be removed, nor the cache stopped, until the session ends.
 *
 * The session doesn't hold the exported object open. An application using it
 * directly, without a filesystem, should keep it open for as long as it uses
 * it: each last close flushes the core and, unless last close purge is
 * disabled for the cache, drops its cached data.
 *
 * Fails with EOPNOTSUPP if the block device is not a core exported object
 * (or a partition of it) of a cache in buffering mode.
 */
struct cas_io_bind {
	/* core exported object, or file or directory on the filesystem on it;
	 * not an O_PATH descriptor
	 */
	__s32 fd;
};

/*
 * Checkpoint of the core.
 * Make the data written to the core so far durable on the core device,
 * without blocking new dirty data. Data still in the page cache is not written
 * to the core yet: sync it first (e.g. fsync()). The flush is run by the cache
 * in the background, spread over duration (finishing at the checkpoint target
 * share of it); it is independent of the management flush, which neither
 * waits for it nor interrupts it. A new checkpoint of the same core taken
 * before the previous one completes replaces it: the requests of both complete
 * when the new one is flushed.
 *
 * The ioctl returns a new file descriptor of the request (O_CLOEXEC):
 * - it polls readable once the request is complete,
 * - read() returns struct cas_io_checkpoint_status (never blocks),
 * - closing it drops the interest in the result; the checkpoint, once taken,
 *   is flushed anyway.
 *
 * A cache in buffering mode can't be disconnected nor its device detached, and
 * the core can't leave the cache while the session is open. On the last
 * close of the core exported object its data is flushed, which completes the
 * checkpoint. A checkpoint fails only if the data can't be flushed.
 *
 * An open session or request descriptor keeps the module loaded.
 */
struct cas_io_checkpoint {
	/* target duration of the flush in seconds, up to a day (86400; EINVAL
	 * above), 0 - as fast as possible
	 */
	__u32 duration;
};

struct cas_io_checkpoint_status {
	/* 1 once the request is complete */
	__u32 done;
	/* when done: 0 if all the data written before the request is on the
	 * core device, -errno otherwise
	 */
	__s32 result;
};

#define CAS_IO_IOCTL_MAGIC 0xCA

#define CAS_IO_BIND _IOW(CAS_IO_IOCTL_MAGIC, 1, struct cas_io_bind)

#define CAS_IO_CHECKPOINT _IOW(CAS_IO_IOCTL_MAGIC, 2, struct cas_io_checkpoint)

#endif /* __CAS_IO_H__ */
