# SPDX-License-Identifier: GPL-3.0-only
"""Exact nonexecuting Tokyo Babel CP932 configuration tab fields."""
from hashlib import sha256


PROFILE = ("profile_tokyo_babel_localization:windows-steam-443380-native-windows-tabs-v1", "1.7.0")
CAST_PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-publisher-voice-cast-v1', '1.8.0')
TAB_PROFILES = frozenset((PROFILE, CAST_PROFILE))
FIELDS = {"general": (341448, 12), "audio": (341464, 12), "input": (341480, 8)}


def selected(profile):
    return (profile.get("profile_id"), profile.get("version")) in TAB_PROFILES


def decode(raw, key):
    offset, width = FIELDS[key]
    captured = raw[offset:offset + width]
    value = captured.rstrip(b"\0")
    if not value or b"\0" in value or raw[offset + width] != 0:
        raise ValueError("Malformed Tokyo Babel configuration tab field")
    decoded = value.decode("cp932", "strict")
    if encode(decoded, width) != captured:
        raise ValueError("Noncanonical Tokyo Babel configuration caption")
    return decoded


def encode(label, width):
    if type(label) is not str or not label.strip() or not label.isprintable() or len(label) > width:
        raise ValueError("Use a printable Tokyo Babel configuration caption")
    wire = label.encode("cp932", "strict")
    if not 0 < len(wire) <= width or wire.decode("cp932", "strict") != label:
        raise ValueError("A CP932 Tokyo Babel caption exceeds its exact reserved width")
    return wire.ljust(width, b"\0")


def author(stock, output, requested):
    if type(requested) is not dict or requested.keys() - FIELDS.keys():
        raise ValueError("Use only the three exact Tokyo Babel configuration tab keys")
    for key, label in requested.items():
        offset, width = FIELDS[key]
        # Stock SHA-256 is checked by the caller. Preserve the fixed terminator
        # and the padding outside the reserved field at each qualified offset.
        if stock[offset + width] != 0 or output[offset:offset + width + 1] != stock[offset:offset + width + 1]:
            raise ValueError("Unexpected Tokyo Babel configuration tab preimage")
        output[offset:offset + width] = encode(label, width)
