# SPDX-License-Identifier: GPL-3.0-only
"""Root Double PC speaker links from two exact native name-setting operands."""
from dataclasses import replace
from struct import unpack_from

from plugins.vn_yeti_regista_inline_text import inline_sn_sdk as baseline
from scriptneko.sdk import Document, FormatError


ENGINE = 'vn_yeti_regista_rare_actors'
TEXT = f'{ENGINE}:root-double-rare-actors'
SETTINGS = {'variant': 'root-double-1035581-inline-source-actors-v1'}
VERSION = '1.0.0'
ANCHOR = 'rare-000027ab'
SOURCE_NAME = '735642287ac405d94ab269d9ed7005c997b17c1e1f2988a7434928ab0722431d'
TARGETS = {
    'rare-000027e9': (10217, 21321),
    'rare-00002849': (10313, 21322),
}


def source_links(scene, units):
    rare = {row.key: row for row in units if row.key.startswith('rare-')}
    if TARGETS.keys().isdisjoint(rare):
        return units
    names = {}
    try:
        anchor = rare[ANCHOR].speaker
        text = baseline.sn_text
        for key, (position, cue) in TARGETS.items():
            native = scene[position - 13:position]
            row = rare[key]
            text.require(row.speaker is None and native[:3] == b'\x47\x0d\x00'
                         and native[7:] == b'\x44\x0a\x00' + cue.to_bytes(2, 'little') + b'\x59',
                         'Unexpected Root Double actor and voice command envelope')
            pointer, = unpack_from('<I', native, 3)
            end = text.string_boundary(scene, pointer, position - 6)
            label = scene[pointer:end]
            name = label.decode('ascii')
            text.require(text.digest(label) == SOURCE_NAME and name == anchor,
                         'Unexpected Root Double source speaker identifier')
            names[key] = name
    except (KeyError, ValueError) as error:
        raise FormatError('actor', 'Could not validate the exact Root Double source speaker pointers') from error
    return tuple(replace(row, speaker=names[row.key]) if row.key in names else row for row in units)


class RootDoubleRareActorScene:
    api_version = 1
    format_id = TEXT
    version = VERSION

    def validate_config(self, value):
        if value != SETTINGS:
            raise FormatError('config', 'Select exact Root Double Windows Steam build 1035581')

    def parse(self, raw, value):
        self.validate_config(value)
        document = baseline.RootDoubleInlineScene().parse(raw, baseline.SETTINGS)
        return replace(document, format_id=TEXT, units=source_links(raw, document.units))

    def render(self, document, translations, value):
        self.validate_config(value)
        if type(document) is not Document:
            raise FormatError('snapshot', 'Expected the original Root Double source scene')
        fresh = self.parse(document.raw, value)
        if document != fresh or document.state != fresh.state:
            raise FormatError('snapshot', 'Root Double source scene changed after opening')
        codec = baseline.RootDoubleInlineScene()
        original = codec.parse(document.raw, baseline.SETTINGS)
        packed = codec.render(original, translations, baseline.SETTINGS)
        reopened = self.parse(packed, value)
        if tuple((row.key, row.speaker) for row in document.units) != tuple(
                (row.key, row.speaker) for row in reopened.units):
            raise FormatError('actor', 'Root Double source speaker links changed during export')
        return packed
