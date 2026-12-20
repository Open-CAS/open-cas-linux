/*
 * Copyright(c) 2026 Unvertical
 * SPDX-License-Identifier: BSD-3-Clause
 */

#ifndef __CAS_BD_EXP_OBJ_PRIV_H__
#define __CAS_BD_EXP_OBJ_PRIV_H__

#include <linux/list.h>
#include <linux/mutex.h>
#include <linux/rwsem.h>
#include <linux/workqueue.h>
#include <linux/blk-mq.h>

#include "exp_obj.h"

struct cas_exp_obj {
	struct list_head list;

	struct cas_disk *dsk;

	struct gendisk *gd;
	struct request_queue *queue;

	struct block_device *locked_bd;

	/* Held for read by a running last_close(), for write to replace owner,
	 * ops and private
	 */
	struct rw_semaphore ops_sem;

	struct module *owner;

	struct cas_exp_obj_ops *ops;

	void (*submit_bio)(struct cas_exp_obj *exp_obj, struct bio *bio);

	const char *dev_name;

	struct mutex openers_lock;
	unsigned int openers;
	bool claimed;
	/* Deleted while open: dismantled on the last close */
	bool deleting;
	struct work_struct delete_work;

	int minor_slot;

	struct blk_mq_tag_set tag_set;

	bool frozen;
	bool passthrough;

	void *private;
};

int __init cas_init_exp_objs(void);

void cas_deinit_exp_objs(void);

void cas_exp_obj_set_error(struct cas_exp_obj *exp_obj);

void cas_exp_obj_delete(struct cas_exp_obj *exp_obj);

#endif
