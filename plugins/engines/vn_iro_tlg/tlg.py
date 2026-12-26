# SPDX-License-Identifier: GPL-3.0-only
"""Compatibility imports for the shared native four-channel TLG6 codec."""
from plugins.vn_kirikiri.tlg6 import (
    HEADER, K, LIMITS, MIX, OPS, UNMIX, decode, encode, pack_plane, require,
    split, transform, unpack_plane, write_bits,
)
