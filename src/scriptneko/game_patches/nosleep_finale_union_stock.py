# SPDX-License-Identifier: GPL-3.0-only
"""Exact separately verified in-scene windows on top of finale captions."""

from scriptneko.adapters.nosleep_avc_title_groups import TITLE_STOCK
from .nosleep_finale_avc_stock import SLOT, STOCK
from .nosleep_finale_extra_stock import STOCKS

PROFILE = ('profile_nosleep_native_assets:en-native-linked-cumulative-finale-groups-v9', '1.9.0')
BASE = {SLOT: STOCK, **STOCKS}


def _extend(name, row):
    path, size, digest, groups = row
    return path, size, digest, dict(sorted({**groups, 8640: TITLE_STOCK[name][-1][8640]}.items()))


STOCKS = {name: _extend(name, row) for name, row in BASE.items()}
