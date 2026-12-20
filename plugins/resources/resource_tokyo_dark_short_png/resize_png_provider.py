# SPDX-License-Identifier: GPL-3.0-only
"""Exact local preview codec for stock-relative Tokyo Dark PNG replacement."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.sdk import RasterImageCodec

from . import palette_png, short_png_resize as native


CODEC = 'resource_tokyo_dark_short_png:short-png-preview'
TABLE_SHA256 = '79f35ee9656c77badf149b3cfa1a65ed8ead5c4e07d6c19e989c6d6a94b28957'


@lru_cache(maxsize=1)
def roster():
    path = Path(__file__).with_name('short_png_roster.json')
    if not 0 < path.stat().st_size < 256 * 1024:
        native.fixed.refuse('The approved Tokyo Dark PNG roster changed')
    data = path.read_bytes()
    if sha256(data).hexdigest() != TABLE_SHA256:
        native.fixed.refuse('The approved Tokyo Dark PNG roster changed')
    slots = json.loads(data)
    if len(slots) != 787:
        native.fixed.refuse('The approved Tokyo Dark PNG roster changed')
    return slots


@lru_cache(maxsize=1)
def indexed_slots():
    return tuple(row for _, row in sorted(roster().items()))


def slot(config):
    if dict(config).keys() != {'slot'} or type(config['slot']) is not int:
        native.fixed.refuse('Select an exact Tokyo Dark PNG member')
    options = indexed_slots()
    if not 0 <= config['slot'] < len(options):
        native.fixed.refuse('The PNG is outside the approved Tokyo Dark source roster')
    return options[config['slot']]


def check_original(raw, selected):
    size, pin, metadata_sha, mode = selected
    if len(raw) != size or sha256(raw).hexdigest() != pin:
        native.fixed.refuse('Use the original PNG selected by the Tokyo Dark recipe')
    if layout_fingerprint(raw, mode) != metadata_sha:
        native.fixed.refuse('Tokyo Dark original PNG metadata does not match the recipe')


def layout_fingerprint(raw, mode):
    records = native.native_header(raw, stock=False)[3]
    if mode == 'palette':
        data = palette_png.stable_chunks(records)
    elif mode == 'resize':
        data = tuple(record for _, record in native.metadata(records))
    else:
        native.fixed.refuse('Unknown Tokyo Dark short PNG edit mode')
    return sha256(b''.join(data)).hexdigest()


class TokyoResizePng(RasterImageCodec):
    def validate_config(self, config):
        slot(config)

    def decode(self, raw, config):
        selected = slot(config)
        if layout_fingerprint(raw, selected[3]) != selected[2]:
            native.fixed.refuse('The PNG must retain its native metadata')
        return super().decode(raw, {'format': 'png'})

    def encode(self, document, replacements, config):
        selected = slot(config)
        check_original(document.raw, selected)
        changed = super().encode(document, replacements, {'format': 'png'})
        writer = palette_png if selected[3] == 'palette' else native
        return writer.rebuild(document.raw, changed) if changed != document.raw else document.raw
