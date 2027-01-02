#
# Copyright(c) 2019-2021 Intel Corporation
# Copyright(c) 2024-2025 Huawei Technologies Co., Ltd.
# Copyright(c) 2026 Unvertical
# SPDX-License-Identifier: BSD-3-Clause
#

from enum import Enum


class ParamName(Enum):
    seq_cutoff = "seq-cutoff"
    seq_detect = "seq-detect"
    cleaning = "cleaning"
    cleaning_alru = "cleaning-alru"
    cleaning_acp = "cleaning-acp"
    prefetch = "prefetch"
    prefetch_readahead = "prefetch-readahead"
    promotion = "promotion"
    promotion_nhit = "promotion-nhit"
    buffering = "buffering"

    def __str__(self):
        return self.value


class OutputFormat(Enum):
    table = 0
    csv = 1


class StatsFilter(Enum):
    all = "all"
    conf = "config"
    usage = "usage"
    req = "request"
    blk = "block"
    err = "error"

    def __str__(self):
        return self.value
