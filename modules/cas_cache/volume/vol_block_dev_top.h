/*
* Copyright(c) 2012-2022 Intel Corporation
* Copyright(c) 2024 Huawei Technologies
* Copyright(c) 2026 Unvertical
* SPDX-License-Identifier: BSD-3-Clause
*/

#ifndef __VOL_BLOCK_DEV_TOP_H__
#define __VOL_BLOCK_DEV_TOP_H__

#include "ocf/ocf.h"
#include "../linux_kernel_version.h"
#include "../../cas_bd/exp_obj.h"

struct cas_priv_top {
	struct cas_exp_obj *exp_obj;

	struct workqueue_struct *expobj_wq;
		/*< Workqueue for I/O handled by top vol */

	ocf_volume_t front_volume;
		/*< Cache/core front volume */

	uint32_t expobj_valid : 1;
		/*!< Bit indicates that exported object was created */

	uint32_t expobj_locked : 1;
		/*!< Non zero value indicates data exported object is locked */

	struct mutex session_lock;
	unsigned int sessions;
		/*!< I/O path sessions bound to the core (buffering mode) */

	int flush_error;
	bool flush_error_last_close;
		/*!< Failed flush of a session end or last close, which can't
		 * return it: kept for casadm until the core is clean
		 */
};

static inline struct cas_priv_top *cas_get_priv_top(ocf_core_t core)
{
	return ocf_core_get_priv(core);
}

static inline bool cas_core_exp_obj_exists(ocf_core_t core)
{
	struct cas_priv_top *priv_top = cas_get_priv_top(core);

	return priv_top ? priv_top->expobj_valid : false;
}

int kcas_core_create_exported_object(ocf_core_t core);
int kcas_core_destroy_exported_object(ocf_core_t core);
int kcas_core_deposit_exported_object(ocf_core_t core);
int kcas_core_claim_exported_object(ocf_core_t core);

int kcas_core_get_id_by_disk(struct gendisk *gd, uint16_t *cache_id,
		uint16_t *core_id);

int kcas_cache_destroy_all_core_exported_objects(ocf_cache_t cache);

int kcas_cache_create_exported_object(ocf_cache_t cache);
int kcas_cache_destroy_exported_object(ocf_cache_t cache);

#endif /* __VOL_BLOCK_DEV_TOP_H__ */
