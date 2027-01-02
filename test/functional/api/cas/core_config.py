#
# Copyright(c) 2024-2025 Huawei Technologies Co., Ltd.
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

from enum import Enum


class CoreStatus(Enum):
    empty = "empty"
    active = "active"
    inactive = "inactive"
    detached = "detached"
    flushing = "flushing"
    flush_error = "flush error"

    def __str__(self):
        return self.value
