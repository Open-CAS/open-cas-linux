/*
* Copyright(c) 2012-2021 Intel Corporation
* Copyright(c) 2024 Huawei Technologies
* Copyright(c) 2026 Unvertical
* SPDX-License-Identifier: BSD-3-Clause
*/


#ifndef __THREADS_H__
#define __THREADS_H__

#include "ocf/ocf.h"
#include "linux_kernel_version.h"

#define CAS_CPUS_ALL -1

int cas_create_queue_thread(ocf_cache_t cache, ocf_queue_t q, int cpu);
void cas_kick_queue_thread(ocf_queue_t q);
void cas_stop_queue_thread(ocf_queue_t q);

int cas_create_timer_thread(ocf_timer_t timer);
void cas_set_timer(ocf_timer_t timer, uint32_t ms);
void cas_stop_timer_thread(ocf_timer_t timer);

#endif /* __THREADS_H__ */
