/*
 * Copyright(c) 2026 Unvertical
 * SPDX-License-Identifier: BSD-3-Clause
 */

#include <linux/anon_inodes.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/kref.h>
#include <linux/miscdevice.h>
#include <linux/poll.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/wait.h>
#include "cas_cache.h"
#include "utils/cas_err.h"
#include "io_checkpoint.h"
#include <cas_io.h>

/*
 * /dev/cas_io: the I/O path interface, see include/cas_io.h. A session and a
 * checkpoint request are each held by an anonymous file. Closing a request
 * only drops the interest in the result: the checkpoint is flushed anyway.
 */

struct cas_io_session {
	uint16_t cache_id;
	uint16_t core_id;
};

struct cas_io_checkpoint_ctx {
	wait_queue_head_t wq;
	spinlock_t lock;
	bool done;
	int result;
	/* one reference for the file, one for the completion */
	struct kref kref;
};

static void cas_io_checkpoint_free(struct kref *kref)
{
	kfree(container_of(kref, struct cas_io_checkpoint_ctx, kref));
}

static void cas_io_checkpoint_end(ocf_core_t core, void *priv, int error)
{
	struct cas_io_checkpoint_ctx *ctx = priv;
	unsigned long flags;

	spin_lock_irqsave(&ctx->lock, flags);
	ctx->result = map_cas_err_to_generic(error);
	ctx->done = true;
	spin_unlock_irqrestore(&ctx->lock, flags);

	wake_up_all(&ctx->wq);

	kref_put(&ctx->kref, cas_io_checkpoint_free);
}

static __poll_t cas_io_checkpoint_poll(struct file *file, poll_table *wait)
{
	struct cas_io_checkpoint_ctx *ctx = file->private_data;
	unsigned long flags;
	bool done;

	poll_wait(file, &ctx->wq, wait);

	spin_lock_irqsave(&ctx->lock, flags);
	done = ctx->done;
	spin_unlock_irqrestore(&ctx->lock, flags);

	return done ? EPOLLIN | EPOLLRDNORM : 0;
}

static ssize_t cas_io_checkpoint_read(struct file *file, char __user *buf,
		size_t count, loff_t *ppos)
{
	struct cas_io_checkpoint_ctx *ctx = file->private_data;
	struct cas_io_checkpoint_status status = {};
	unsigned long flags;

	if (count < sizeof(status))
		return -EINVAL;

	spin_lock_irqsave(&ctx->lock, flags);
	status.done = ctx->done;
	status.result = ctx->result;
	spin_unlock_irqrestore(&ctx->lock, flags);

	if (copy_to_user(buf, &status, sizeof(status)))
		return -EFAULT;

	return sizeof(status);
}

static int cas_io_checkpoint_release(struct inode *inode, struct file *file)
{
	struct cas_io_checkpoint_ctx *ctx = file->private_data;

	kref_put(&ctx->kref, cas_io_checkpoint_free);

	return 0;
}

static const struct file_operations cas_io_checkpoint_fops = {
	.owner = THIS_MODULE,
	.poll = cas_io_checkpoint_poll,
	.read = cas_io_checkpoint_read,
	.release = cas_io_checkpoint_release,
	.llseek = noop_llseek,
};

static int cas_io_checkpoint(struct cas_io_session *session,
		struct cas_io_checkpoint *req)
{
	struct cas_io_checkpoint_ctx *ctx;
	int result;

	ctx = kzalloc(sizeof(*ctx), GFP_KERNEL);
	if (!ctx)
		return -ENOMEM;

	init_waitqueue_head(&ctx->wq);
	spin_lock_init(&ctx->lock);
	kref_init(&ctx->kref);
	kref_get(&ctx->kref);

	result = cache_mngt_core_checkpoint(session->cache_id, session->core_id,
			req->duration, cas_io_checkpoint_end, ctx);
	if (result) {
		kfree(ctx);
		return map_cas_err_to_generic(result);
	}

	result = anon_inode_getfd("[cas_checkpoint]", &cas_io_checkpoint_fops,
			ctx, O_RDONLY | O_CLOEXEC);
	if (result < 0)
		kref_put(&ctx->kref, cas_io_checkpoint_free);

	return result;
}

static long cas_io_session_ioctl(struct file *file, unsigned int cmd,
		unsigned long arg)
{
	struct cas_io_session *session = file->private_data;
	struct cas_io_checkpoint req;

	if (cmd != CAS_IO_CHECKPOINT)
		return -ENOTTY;

	if (copy_from_user(&req, (void __user *)arg, sizeof(req)))
		return -EFAULT;

	return cas_io_checkpoint(session, &req);
}

static int cas_io_session_release(struct inode *inode, struct file *file)
{
	struct cas_io_session *session = file->private_data;

	cache_mngt_core_session_unbind(session->cache_id, session->core_id);
	kfree(session);

	return 0;
}

static const struct file_operations cas_io_session_fops = {
	.owner = THIS_MODULE,
	.unlocked_ioctl = cas_io_session_ioctl,
	.release = cas_io_session_release,
	.llseek = noop_llseek,
};

static struct block_device *cas_io_get_bdev(struct file *file)
{
	struct inode *inode = file_inode(file);

	if (S_ISBLK(inode->i_mode))
		return I_BDEV(file->f_mapping->host);

	return inode->i_sb->s_bdev;
}

static int cas_io_bind(struct cas_io_bind *req)
{
	struct cas_io_session *session;
	struct block_device *bdev;
	struct file *file;
	int result;

	file = fget(req->fd);
	if (!file)
		return -EBADF;

	/* An O_PATH descriptor proves no access to the file */
	if (file->f_mode & FMODE_PATH) {
		result = -EBADF;
		goto put_file;
	}

	/* The open file keeps the exported object in place for the time of the
	 * binding, so its name can't be reused for another core
	 */
	bdev = cas_io_get_bdev(file);
	if (!bdev) {
		result = -EOPNOTSUPP;
		goto put_file;
	}

	session = kzalloc(sizeof(*session), GFP_KERNEL);
	if (!session) {
		result = -ENOMEM;
		goto put_file;
	}

	if (kcas_core_get_id_by_disk(bdev->bd_disk, &session->cache_id,
			&session->core_id)) {
		result = -EOPNOTSUPP;
		goto free_session;
	}

	result = cache_mngt_core_session_bind(session->cache_id,
			session->core_id);
	if (result) {
		result = map_cas_err_to_generic(result);
		goto free_session;
	}

	result = anon_inode_getfd("[cas_session]", &cas_io_session_fops,
			session, O_RDWR | O_CLOEXEC);
	if (result < 0) {
		cache_mngt_core_session_unbind(session->cache_id,
				session->core_id);
		goto free_session;
	}

	fput(file);
	return result;

free_session:
	kfree(session);
put_file:
	fput(file);
	return result;
}

static long cas_io_ioctl(struct file *file, unsigned int cmd,
		unsigned long arg)
{
	struct cas_io_bind req;

	if (cmd != CAS_IO_BIND)
		return -ENOTTY;

	if (copy_from_user(&req, (void __user *)arg, sizeof(req)))
		return -EFAULT;

	return cas_io_bind(&req);
}

static const struct file_operations cas_io_fops = {
	.owner = THIS_MODULE,
	.unlocked_ioctl = cas_io_ioctl,
	.llseek = noop_llseek,
};

static struct miscdevice cas_io_device = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "cas_io",
	.fops = &cas_io_fops,
	.mode = 0666,
};

int __init cas_io_device_init(void)
{
	return misc_register(&cas_io_device);
}

void cas_io_device_deinit(void)
{
	misc_deregister(&cas_io_device);
}
