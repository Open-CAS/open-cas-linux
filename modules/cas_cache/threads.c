/*
* Copyright(c) 2012-2022 Intel Corporation
* Copyright(c) 2024-2025 Huawei Technologies
* Copyright(c) 2026 Unvertical
* SPDX-License-Identifier: BSD-3-Clause
*/

#include "threads.h"
#include "cas_cache.h"

#define MAX_THREAD_NAME_SIZE 48

/* Timer not armed */
#define CAS_TIMER_IDLE S64_MAX

struct cas_thread_info {
	char name[MAX_THREAD_NAME_SIZE];
	atomic_t stop;
	/* timer deadline in jiffies64, CAS_TIMER_IDLE if none */
	atomic64_t when;
	struct completion compl;
	wait_queue_head_t wq;
	struct task_struct *thread;
};

static int _cas_io_queue_thread(void *data)
{
	ocf_queue_t q = data;
	struct cas_thread_info *info;

	BUG_ON(!q);

	/* complete the creation of the thread */
	info = ocf_queue_get_priv(q);
	BUG_ON(!info);

	CAS_DAEMONIZE(info->thread->comm);

	complete(&info->compl);

	/* Continue working until signaled to exit. */
	do {
		/* Wait until there are completed read misses from the HDDs,
		 * or a stop.
		 */
		wait_event_interruptible(info->wq, ocf_queue_pending_io(q) ||
				atomic_read(&info->stop));

		ocf_queue_run(q);

	} while (!atomic_read(&info->stop) || ocf_queue_pending_io(q));

	WARN(ocf_queue_pending_io(q), "Still pending IO requests\n");

	/* If we get here, then thread was signalled to terminate.
	 * So, let's complete and exit.
	 */
	CAS_COMPLETE_AND_EXIT(&info->compl, 0);

	return 0;
}

static int _cas_timer_thread(void *data)
{
	ocf_timer_t timer = data;
	struct cas_thread_info *info;
	s64 when, now;
	long timeout;

	/* complete the creation of the thread */
	info = ocf_timer_get_priv(timer);
	BUG_ON(!info);

	CAS_DAEMONIZE(info->thread->comm);

	complete(&info->compl);

	while (!atomic_read(&info->stop)) {
		now = (s64)get_jiffies_64();
		when = atomic64_read(&info->when);

		if (now < when) {
			timeout = min_t(s64, when - now, MAX_SCHEDULE_TIMEOUT);
			wait_event_interruptible_timeout(info->wq,
					atomic64_read(&info->when) != when ||
					atomic_read(&info->stop), timeout);
			continue;
		}

		/* Disarm, unless a new deadline was set meanwhile */
		if (atomic64_cmpxchg(&info->when, when,
				CAS_TIMER_IDLE) != when) {
			continue;
		}

		ocf_timer_run(timer);
	}

	CAS_COMPLETE_AND_EXIT(&info->compl, 0);

	return 0;
}

static int _cas_create_thread(struct cas_thread_info **pinfo,
		int (*threadfn)(void *), void *priv, int cpu,
		const char *fmt, ...)
{
	struct cas_thread_info *info;
	struct task_struct *thread;
	va_list args;

	info = kzalloc(sizeof(*info), GFP_KERNEL);
	if (!info)
		return -ENOMEM;

	atomic_set(&info->stop, 0);
	atomic64_set(&info->when, CAS_TIMER_IDLE);
	init_completion(&info->compl);
	init_waitqueue_head(&info->wq);

	va_start(args, fmt);
	vsnprintf(info->name, sizeof(info->name), fmt, args);
	va_end(args);

	thread = kthread_create(threadfn, priv, "%s", info->name);
	if (IS_ERR(thread)) {
		kfree(info);
		/* Propagate error code as PTR_ERR */
		return PTR_ERR(thread);
	}
	info->thread = thread;

	/* Affinitize thread to core */
	if (cpu != CAS_CPUS_ALL)
		kthread_bind(thread, cpu);

	if (pinfo)
		*pinfo = info;

	return 0;

}

static void _cas_start_thread(struct cas_thread_info *info)
{
	wake_up_process(info->thread);
	wait_for_completion(&info->compl);

	printk(KERN_DEBUG "Thread %s started\n", info->name);
}

static void _cas_stop_thread(struct cas_thread_info *info)
{
	if (info && info->thread) {
		reinit_completion(&info->compl);
		atomic_set(&info->stop, 1);
		wake_up(&info->wq);
		wait_for_completion(&info->compl);
		printk(KERN_DEBUG "Thread %s stopped\n", info->name);
	}
	kfree(info);
}

int cas_create_queue_thread(ocf_cache_t cache, ocf_queue_t q, int cpu)
{
	struct cas_thread_info *info;
	const char *cache_num = ocf_cache_get_name(cache) + 5;
	int result;

	if (cpu == -1) {
		result = _cas_create_thread(&info, _cas_io_queue_thread,
				q, cpu, "cas_mngt_%s", cache_num);
	} else {
		result = _cas_create_thread(&info, _cas_io_queue_thread,
				q, cpu, "cas_io_%s_%d", cache_num, cpu);
	}
	if (!result) {
		ocf_queue_set_priv(q, info);
		_cas_start_thread(info);
	}

	return result;
}

void cas_kick_queue_thread(ocf_queue_t q)
{
	struct cas_thread_info *info = ocf_queue_get_priv(q);
	wake_up(&info->wq);
}


void cas_stop_queue_thread(ocf_queue_t q)
{
	struct cas_thread_info *info = ocf_queue_get_priv(q);
	ocf_queue_set_priv(q, NULL);
	_cas_stop_thread(info);
}

int cas_create_timer_thread(ocf_timer_t timer)
{
	struct cas_thread_info *info;
	ocf_cache_t cache = ocf_timer_get_cache(timer);
	int result;

	result = _cas_create_thread(&info, _cas_timer_thread, timer,
			CAS_CPUS_ALL, "cas_tm_%s",
			ocf_cache_get_name(cache));
	if (!result) {
		ocf_timer_set_priv(timer, info);
		_cas_start_thread(info);
	}

	return result;
}

void cas_set_timer(ocf_timer_t timer, uint32_t ms)
{
	struct cas_thread_info *info = ocf_timer_get_priv(timer);

	atomic64_set(&info->when,
			(s64)get_jiffies_64() + msecs_to_jiffies(ms));
	wake_up(&info->wq);
}

void cas_stop_timer_thread(ocf_timer_t timer)
{
	struct cas_thread_info *info = ocf_timer_get_priv(timer);
	_cas_stop_thread(info);
	ocf_timer_set_priv(timer, NULL);
}

