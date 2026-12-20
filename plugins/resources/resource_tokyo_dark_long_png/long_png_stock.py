# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary Tokyo Dark PNGs with bounded stock-delta output geometry."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from plugins.vn_tokyo_dark_selected.short_png import PAD, chunk
from scriptneko.sdk import parse_png_chunks
from scriptneko.sdk import DELTA_BLOCK_BYTES as BLOCK, stock_delta_geometry
from scriptneko.sdk import GameAssetError, RasterImageCodec


CODEC = 'resource_tokyo_dark_long_png:long-png-stock-sized'
TABLE_SHA256 = 'dcdaac20a19ad56e337053ce915a8e3bddb52dfd4b5025b065337082b8894223'
MAX_NATIVE = 32 * 1024**2


@lru_cache(maxsize=1)
def roster():
    path = Path(__file__).with_name('long_png_roster.json')
    if not 0 < path.stat().st_size < 128 * 1024:
        raise GameAssetError('source_changed', 'The Tokyo Dark image roster exceeds its byte limit')
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != TABLE_SHA256:
        raise GameAssetError('source_changed', 'The Tokyo Dark image roster changed')
    rows = json.loads(raw)
    if len(rows) != 517:
        raise GameAssetError('source_changed', 'The Tokyo Dark image roster changed')
    return rows


@lru_cache(maxsize=1)
def indexed_slots():
    return tuple(sorted(roster()))


def slot(config):
    if set(config) != {'slot'} or type(config['slot']) is not int:
        raise GameAssetError('config', 'Select an exact Tokyo Dark large PNG')
    index = config['slot']
    if not 0 <= index < len(indexed_slots()):
        raise GameAssetError('config', 'Select an exact Tokyo Dark large PNG')
    return indexed_slots()[index]


def check_original(raw, name):
    size, pin, _width, _height = roster()[name]
    if len(raw) != size or sha256(raw).hexdigest() != pin:
        raise GameAssetError('source_changed', 'Use the exact original Tokyo Dark PNG')


def geometry(before, after):
    if not BLOCK <= before <= MAX_NATIVE or not BLOCK <= after <= MAX_NATIVE:
        return None
    return stock_delta_geometry(before, after)


def bounded_png(before, revised):
    if geometry(len(before), len(revised)):
        return revised
    _, _, _, records, trailer = parse_png_chunks(revised, atlas=True)
    if trailer or records[-1][:2] != (b'IEND', b'') or any(tag == PAD for tag, _, _ in records):
        raise GameAssetError('invalid_image', 'Cannot add stock-delta padding to this native PNG')
    needed = (-len(revised) - 12) % BLOCK
    target_size = len(revised) + needed + 12
    if not geometry(len(before), target_size):
        raise GameAssetError('limit', 'The edited PNG exceeds its stock-relative output geometry')
    return revised[:-12] + chunk(PAD, bytes(needed)) + revised[-12:]


class TokyoOrdinaryStockPng(RasterImageCodec):
    def validate_config(self, config):
        slot(config)

    def decode(self, raw, config):
        name = slot(config)
        size, pin, width, height = roster()[name]
        if len(raw) != size or sha256(raw).hexdigest() != pin:
            if not geometry(size, len(raw)):
                raise GameAssetError('invalid_image', 'The edited Tokyo Dark PNG has invalid stock-delta geometry')
            actual_width, actual_height, _, chunks, _trailer = parse_png_chunks(raw, atlas=True)
            pads = [(index, payload) for index,(kind,payload,_) in enumerate(chunks) if kind == PAD]
            if ((actual_width, actual_height) != (width, height) or
                    pads and (len(pads) != 1 or pads[0][0] != len(chunks) - 2
                              or len(pads[0][1]) >= BLOCK or any(pads[0][1]))):
                raise GameAssetError('invalid_image', 'The edited Tokyo Dark PNG changed its canvas or padding')
        return super().decode(raw, {'format': 'png'})

    def encode(self, document, replacements, config):
        original = document.raw
        check_original(original, slot(config))
        revised = super().encode(document, replacements, {'format': 'png'})
        return bounded_png(original, revised) if revised != original else original
