# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed Nora cursor DIBs with a single image and an explicit hotspot."""
from struct import unpack_from

from scriptneko.sdk import GameAssetError, ImageFrame, decode_png_rgba, encode_rgba_png

from . import marco_ui

CURSOR = {'variant': 'nora-ui-cursor-v1'}


def _require(ok):
    if not ok:
        raise GameAssetError('variant', 'Expected the reviewed single-image Nora cursor layout')


def cursor(raw):
    _require(type(raw) is bytes and len(raw) == 4286)
    fields = unpack_from('<HHHBBBBHHII', raw)
    _require(fields[:7] == (0, 2, 1, 32, 32, 0, 0) and fields[7:9] in ((5, 0), (15, 3))
             and fields[9:] == (4264, 22))
    _require(unpack_from('<IiiHHIIiiII', raw, 22) == (40, 32, 64, 1, 32, 0, 4224, 0, 0, 0, 0))
    plane = raw[62:4158]
    _require(marco_ui._mask(32, 32, plane) == raw[4158:])
    return marco_ui._flip(32, plane)


def cursor_frame(raw):
    return ImageFrame('cursor', encode_rgba_png(32, 32, cursor(raw)), 32, 32)


def write_cursor(raw, edits):
    old = cursor(raw)
    _require(type(edits) is dict and edits.keys() <= {'cursor'})
    if not edits:
        return raw
    width, height, pixels = decode_png_rgba(edits['cursor'])
    _require((width, height) == (32, 32))
    if pixels == old:
        return raw
    plane = marco_ui._flip(32, pixels)
    output = raw[:62] + plane + marco_ui._mask(32, 32, plane)
    _require(cursor(output) == pixels)
    return output


def verify_cursor(old, raw):
    cursor(old)
    cursor(raw)
    _require(old[:62] == raw[:62])
