# SPDX-License-Identifier: GPL-3.0-only
"""Separate native PAC storage3: every member is zlib-compressed.

Compression enum/IsPacked facts: GARbro MIT revision
b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0, ArcFormats/Nexas/ArcPAC.cs.
No upstream implementation is incorporated. Storage4 guards stay unchanged.
"""

from collections.abc import Mapping
from .archive import NexasPac4, Record, fail

VARIANT = "nexas-pac3-always-zlib-graphics-v1"


class _AlwaysZlib(Record):
    @property
    def compressed(self):
        return True


class NexasPac3(NexasPac4):
    codec_id = "vn_nexas:pac3-zlib"
    _header_storage = 3
    _record_type = _AlwaysZlib

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {
            "variant": VARIANT,
            "projection": "graphics",
        }:
            fail("config", "Select the exact always-zlib NeXAS PAC3 graphics variant")
