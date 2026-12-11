#
# Copyright(c) 2019-2022 Intel Corporation
# Copyright(c) 2024-2025 Huawei Technologies Co., Ltd.
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

import copy

from enum import Enum, IntFlag

from test_tools.os_tools import get_kernel_module_parameter
from type_def.size import Size, Unit
from type_def.time import Time


class CacheLineSize(Enum):
    LINE_4KiB = Size(4, Unit.KibiByte)
    LINE_8KiB = Size(8, Unit.KibiByte)
    LINE_16KiB = Size(16, Unit.KibiByte)
    LINE_32KiB = Size(32, Unit.KibiByte)
    LINE_64KiB = Size(64, Unit.KibiByte)
    DEFAULT = LINE_4KiB

    def __int__(self):
        return int(self.value.get_value())


class CacheModeTrait(IntFlag):
    InsertWrite = 1
    InsertRead = 2
    LazyWrites = 4


class CacheMode(Enum):
    WT = "Write-Through"
    WB = "Write-Back"
    WA = "Write-Around"
    PT = "Pass-Through"
    WO = "Write-Only"
    DEFAULT = WT

    def __str__(self):
        return self.value

    @staticmethod
    def get_traits(cache_mode) -> CacheModeTrait:
        match cache_mode:
            case CacheMode.PT:
                return CacheModeTrait(0)
            case CacheMode.WT:
                return CacheModeTrait.InsertRead | CacheModeTrait.InsertWrite
            case CacheMode.WB:
                return (
                    CacheModeTrait.InsertRead
                    | CacheModeTrait.InsertWrite
                    | CacheModeTrait.LazyWrites
                )
            case CacheMode.WO:
                return CacheModeTrait.InsertWrite | CacheModeTrait.LazyWrites
            case CacheMode.WA:
                return CacheModeTrait.InsertRead

    @staticmethod
    def with_traits(flags: CacheModeTrait) -> list:
        return [m for m in CacheMode if all(map(lambda t: t in CacheMode.get_traits(m), flags))]

    @staticmethod
    def without_traits(flags: CacheModeTrait) -> list:
        return [m for m in CacheMode if not any(map(lambda t: t in CacheMode.get_traits(m), flags))]

    @staticmethod
    def with_any_trait(flags: CacheModeTrait) -> list:
        return [m for m in CacheMode if any(map(lambda t: t in CacheMode.get_traits(m), flags))]


class SeqCutOffPolicy(Enum):
    full = "full"
    always = "always"
    never = "never"
    DEFAULT = full

    @classmethod
    def from_name(cls, name):
        for policy_name, policy in SeqCutOffPolicy.__members__.items():
            if name == policy_name:
                return policy

        raise ValueError(f"{name} is not a valid sequential cut off name")

    def __str__(self):
        return self.value


class MetadataMode(Enum):
    normal = "normal"
    DEFAULT = normal

    def __str__(self):
        return self.value


class CleaningPolicy(Enum):
    alru = "ALRU"
    nop = "NOP"
    acp = "ACP"
    DEFAULT = alru

    def __str__(self):
        return self.value


class PromotionPolicy(Enum):
    always = "always"
    nhit = "nhit"
    DEFAULT = always

    def __str__(self):
        return self.value


class PrefetchPolicy(IntFlag):
    none = 0
    readahead = 1
    region = 2
    DEFAULT = none

    @classmethod
    def from_name(cls, name):
        policy = cls.none
        for policy_name in name.strip().split(","):
            policy_name = policy_name.strip()
            if policy_name == cls.none.name:
                continue
            if policy_name not in cls.__members__:
                raise ValueError(f"{policy_name} is not a valid prefetch policy name")
            policy |= cls[policy_name]

        return policy

    @classmethod
    def all_policies(cls):
        policy = cls.none
        for member in cls:
            policy |= member

        return policy

    def __str__(self):
        enabled = [member.name for member in PrefetchPolicy if member.value and member in self]

        return ",".join(enabled) if enabled else PrefetchPolicy.none.name


class CacheStatus(Enum):
    not_running = "not running"
    running = "running"
    stopping = "stopping"
    initializing = "initializing"
    flushing = "flushing"
    incomplete = "incomplete"
    standby = "standby"
    standby_detached = "standby detached"
    detached = "detached"

    def __str__(self):
        return self.value


class FlushParametersAlru:
    def __init__(
        self,
        activity_threshold: Time | None = None,
        flush_max_buffers: int | None = None,
        staleness_time: Time | None = None,
        wake_up_time: Time | None = None,
        dirty_ratio_threshold: int | None = None,
        dirty_ratio_inertia: Size | None = None
    ):
        self.activity_threshold = activity_threshold
        self.flush_max_buffers = flush_max_buffers
        self.staleness_time = staleness_time
        self.wake_up_time = wake_up_time
        self.dirty_ratio_threshold = dirty_ratio_threshold
        self.dirty_ratio_inertia = dirty_ratio_inertia

    def __eq__(self, other):
        def fill_default(p):
            default = self.default_alru_params()
            p = copy.copy(p)
            p.activity_threshold = p.activity_threshold or default.activity_threshold
            p.flush_max_buffers = p.flush_max_buffers or default.flush_max_buffers
            p.staleness_time = p.staleness_time or default.staleness_time
            p.wake_up_time = p.wake_up_time or default.wake_up_time
            p.dirty_ratio_threshold = p.dirty_ratio_threshold or default.dirty_ratio_threshold
            p.dirty_ratio_inertia = p.dirty_ratio_inertia or default.dirty_ratio_inertia
            return p

        a = fill_default(self)
        b = fill_default(other)

        return (
            a.activity_threshold == b.activity_threshold
            and a.flush_max_buffers == b.flush_max_buffers
            and a.staleness_time == b.staleness_time
            and a.wake_up_time == b.wake_up_time
            and a.dirty_ratio_threshold == b.dirty_ratio_threshold
            and a.dirty_ratio_inertia == b.dirty_ratio_inertia
        )

    def __str__(self):
        ret = [
            "activity threshold: "
            + (f"{self.activity_threshold}" if self.activity_threshold is not None else "default"),
            "flush max buffers: "
            + (f"{self.flush_max_buffers}" if self.flush_max_buffers is not None else "default"),
            "staleness time: "
            + (f"{self.staleness_time}" if self.staleness_time is not None else "default"),
            "wake up time: "
            + (f"{self.wake_up_time}" if self.wake_up_time is not None else "default"),
            "dirty ratio trigger threshold: "
            + (f"{self.dirty_ratio_threshold}" if self.dirty_ratio_threshold is not None else "default"),
            "dirty ratio trigger inertia: "
            + (f"{self.dirty_ratio_inertia.set_unit(Unit.MebiByte)}" if self.dirty_ratio_inertia is not None else "default"),
        ]
        return " | ".join(ret)

    @staticmethod
    def alru_params_range():
        alru_params = FlushParametersAlru()
        alru_params.activity_threshold = (0, 1000000)
        alru_params.flush_max_buffers = (1, 10000)
        alru_params.staleness_time = (1, 3600)
        alru_params.wake_up_time = (0, 3600)
        alru_params.dirty_ratio_threshold = (0, 100)
        alru_params.dirty_ratio_inertia = (0, (2**32 - 1) // Unit.MebiByte.get_value())
        return alru_params

    @staticmethod
    def default_alru_params():
        alru_params = FlushParametersAlru()
        alru_params.activity_threshold = Time(milliseconds=10000)
        alru_params.flush_max_buffers = 100
        alru_params.staleness_time = Time(seconds=120)
        alru_params.wake_up_time = Time(seconds=20)
        alru_params.dirty_ratio_threshold = 100
        alru_params.dirty_ratio_inertia = Size(128, Unit.MebiByte)
        return alru_params


class FlushParametersAcp:
    def __init__(self, flush_max_buffers: int = None, wake_up_time: Time = None):
        self.flush_max_buffers = flush_max_buffers
        self.wake_up_time = wake_up_time

    def __eq__(self, other):
        def fill_default(p):
            default = self.default_acp_params()
            p = copy.copy(p)
            p.flush_max_buffers = p.flush_max_buffers or default.flush_max_buffers
            p.wake_up_time = p.wake_up_time or default.wake_up_time
            return p

        a = fill_default(self)
        b = fill_default(other)

        return (
            a.flush_max_buffers == b.flush_max_buffers
            and a.wake_up_time == b.wake_up_time
        )

    def __str__(self):
        ret = [
            "flush max buffers: "
            + (f"{self.flush_max_buffers}" if self.flush_max_buffers is not None else "default"),
            "wake up time: "
            + (f"{self.wake_up_time}" if self.wake_up_time is not None else "default"),
        ]
        return " | ".join(ret)

    @staticmethod
    def acp_params_range():
        acp_params = FlushParametersAcp()
        acp_params.flush_max_buffers = (1, 10000)
        acp_params.wake_up_time = (0, 10000)
        return acp_params

    @staticmethod
    def default_acp_params():
        acp_params = FlushParametersAcp()
        acp_params.flush_max_buffers = 128
        acp_params.wake_up_time = Time(milliseconds=10)
        return acp_params


class SeqCutOffParameters:
    def __init__(self, policy: SeqCutOffPolicy = None, threshold: Size = None):
        self.policy = policy
        self.threshold = threshold

    def __eq__(self, other):
        def fill_default(p):
            default = self.default_seq_cut_off_params()
            p = copy.copy(p)
            p.policy = p.policy or default.policy
            p.threshold = p.threshold or default.threshold
            return p

        a = fill_default(self)
        b = fill_default(other)

        return a.policy == b.policy and a.threshold == b.threshold

    @staticmethod
    def default_seq_cut_off_params():
        return SeqCutOffParameters(
            threshold=Size(1024, Unit.KibiByte),
            policy=SeqCutOffPolicy.full,
        )


class SeqDetectParameters:
    def __init__(self, promotion_count: int = None, promotion_threshold: Size = None):
        self.promotion_count = promotion_count
        self.promotion_threshold = promotion_threshold

    def __eq__(self, other):
        def fill_default(p):
            default = self.default_seq_detect_params()
            p = copy.copy(p)
            p.promotion_count = p.promotion_count or default.promotion_count
            p.promotion_threshold = p.promotion_threshold or default.promotion_threshold
            return p

        a = fill_default(self)
        b = fill_default(other)

        return (
            a.promotion_count == b.promotion_count
            and a.promotion_threshold == b.promotion_threshold
        )

    @staticmethod
    def default_seq_detect_params():
        return SeqDetectParameters(
            promotion_count=8,
            promotion_threshold=Size(1024, Unit.KibiByte),
        )


class PromotionParametersNhit:
    def __init__(self, threshold: int = None, trigger: int = None):
        self.threshold = threshold
        self.trigger = trigger

    def __eq__(self, other):
        def fill_default(p):
            default = self.default_nhit_params()
            p = copy.copy(p)
            p.threshold = p.threshold or default.threshold
            p.trigger = p.trigger or default.trigger
            return p

        a = fill_default(self)
        b = fill_default(other)

        return a.threshold == b.threshold and a.trigger == b.trigger

    @staticmethod
    def nhit_params_range():
        nhit_params = PromotionParametersNhit()
        nhit_params.threshold = (2, 1000)
        nhit_params.trigger = (0, 100)
        return nhit_params

    @staticmethod
    def default_nhit_params():
        nhit_params = PromotionParametersNhit()
        nhit_params.threshold = 3
        nhit_params.trigger = 80
        return nhit_params


class PrefetchParametersReadahead:
    def __init__(self, threshold: Size = None):
        self.threshold = threshold

    def __eq__(self, other):
        def fill_default(p):
            default = self.default_readahead_params()
            p = copy.copy(p)
            p.threshold = p.threshold if p.threshold is not None else default.threshold
            return p

        a = fill_default(self)
        b = fill_default(other)

        return a.threshold == b.threshold

    @staticmethod
    def readahead_params_range():
        readahead_params = PrefetchParametersReadahead()
        readahead_params.threshold = (0, 4194303)
        return readahead_params

    @staticmethod
    def default_readahead_params():
        readahead_params = PrefetchParametersReadahead()
        readahead_params.threshold = Size(64, Unit.KibiByte)
        return readahead_params


class PrefetchParametersRegion:
    def __init__(self, region_size: Size = None, region_count: int = None,
                 max_io_size: Size = None):
        self.region_size = region_size
        self.region_count = region_count
        self.max_io_size = max_io_size

    def __eq__(self, other):
        return (
            self.region_size == other.region_size
            and self.region_count == other.region_count
            and self.max_io_size == other.max_io_size
        )

    @staticmethod
    def region_params_range():
        # KiB; region_size must be a power of two, region_size * region_count <= 8 MiB
        region_params = PrefetchParametersRegion()
        region_params.region_size = (4, 2048)
        region_params.region_count = (1, 64)
        region_params.max_io_size = (4, 2048)
        return region_params

    @staticmethod
    def default_region_params():
        region_params = PrefetchParametersRegion()
        region_params.region_size = Size(32, Unit.KibiByte)
        region_params.region_count = 1
        region_params.max_io_size = Size(32, Unit.KibiByte)
        return region_params


# Specify how IO requests unaligned to 4KiB should be handled
class UnalignedIo(Enum):
    PT = 0  # use PT mode
    cache = 1  # use current cache mode
    DEFAULT = cache


# Specify if IO scheduler will be used when handling IO requests
class UseIoScheduler(Enum):
    off = 0
    on = 1
    DEFAULT = on


class KernelParameters:
    seq_cut_off_mb_DEFAULT = 1
    max_writeback_queue_size_DEFAULT = 65536
    writeback_queue_unblock_size_DEFAULT = 60000

    def __init__(
        self,
        unaligned_io: UnalignedIo = None,
        use_io_scheduler: UseIoScheduler = None,
        seq_cut_off_mb: int = None,
        max_writeback_queue_size: int = None,
        writeback_queue_unblock_size: int = None,
    ):
        self.unaligned_io = unaligned_io
        self.use_io_scheduler = use_io_scheduler
        # Specify default sequential cut off threshold value in MiB
        # 0 - sequential cut off disabled, 1 or larger = sequential cut off threshold (default is 1)
        self.seq_cut_off_mb = seq_cut_off_mb
        # Specify optimal write queue size, default - 65536
        self.max_writeback_queue_size = max_writeback_queue_size
        # Specify unblock threshold for write queue, default - 60000
        self.writeback_queue_unblock_size = writeback_queue_unblock_size

    def __eq__(self, other):
        return (
            equal_or_default(self.unaligned_io, other.unaligned_io, UnalignedIo.DEFAULT)
            and equal_or_default(
                self.use_io_scheduler, other.use_io_scheduler, UseIoScheduler.DEFAULT
            )
            and equal_or_default(
                self.seq_cut_off_mb, other.seq_cut_off_mb, self.seq_cut_off_mb_DEFAULT
            )
            and equal_or_default(
                self.max_writeback_queue_size,
                other.max_writeback_queue_size,
                self.max_writeback_queue_size_DEFAULT,
            )
            and equal_or_default(
                self.writeback_queue_unblock_size,
                other.writeback_queue_unblock_size,
                self.writeback_queue_unblock_size_DEFAULT,
            )
        )

    @classmethod
    def DEFAULT(cls):
        return KernelParameters(
            UnalignedIo.DEFAULT,
            UseIoScheduler.DEFAULT,
            cls.seq_cut_off_mb_DEFAULT,
            cls.max_writeback_queue_size_DEFAULT,
            cls.writeback_queue_unblock_size_DEFAULT,
        )

    @staticmethod
    def read_current_settings():
        module = "cas_cache"
        return KernelParameters(
            UnalignedIo(int(get_kernel_module_parameter(module, "unaligned_io"))),
            UseIoScheduler(int(get_kernel_module_parameter(module, "use_io_scheduler"))),
            int(get_kernel_module_parameter(module, "seq_cut_off_mb")),
            int(get_kernel_module_parameter(module, "max_writeback_queue_size")),
            int(get_kernel_module_parameter(module, "writeback_queue_unblock_size")),
        )

    def get_parameter_dictionary(self):
        params = {}
        if self.unaligned_io not in [None, UnalignedIo.DEFAULT]:
            params["unaligned_io"] = str(self.unaligned_io.value)
        if self.use_io_scheduler not in [None, UseIoScheduler.DEFAULT]:
            params["use_io_scheduler"] = str(self.use_io_scheduler.value)
        if self.seq_cut_off_mb not in [None, self.seq_cut_off_mb_DEFAULT]:
            params["seq_cut_off_mb"] = str(self.seq_cut_off_mb)
        if self.max_writeback_queue_size not in [
            None,
            self.max_writeback_queue_size_DEFAULT,
        ]:
            params["max_writeback_queue_size"] = str(self.max_writeback_queue_size)
        if self.writeback_queue_unblock_size not in [
            None,
            self.writeback_queue_unblock_size_DEFAULT,
        ]:
            params["writeback_queue_unblock_size"] = str(self.writeback_queue_unblock_size)
        return params


# TODO: Use case for this will be to iterate over configurations (kernel params such as
# TODO: io scheduler, metadata layout) and prepare env before starting cache
class CacheConfig:
    def __init__(
        self,
        cache_line_size: CacheLineSize = CacheLineSize.DEFAULT,
        cache_mode: CacheMode = CacheMode.DEFAULT,
        cleaning_policy: CleaningPolicy = CleaningPolicy.DEFAULT,
        kernel_parameters=None,
    ):
        self.cache_line_size = cache_line_size
        self.cache_mode = cache_mode
        self.cleaning_policy = cleaning_policy
        self.kernel_parameters = kernel_parameters

    def __eq__(self, other):
        return (
            self.cache_line_size == other.cache_line_size
            and self.cache_mode == other.cache_mode
            and self.cleaning_policy == other.cleaning_policy
            and equal_or_default(
                self.kernel_parameters,
                other.kernel_parameters,
                KernelParameters.DEFAULT,
            )
        )


def equal_or_default(item1, item2, default):
    return (item1 if item1 is not None else default) == (item2 if item2 is not None else default)
