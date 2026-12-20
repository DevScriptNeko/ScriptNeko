# SPDX-License-Identifier: GPL-3.0-only
"""Detached, build-pinned Ever17 SC3 startup UI writer."""

from collections.abc import Mapping
from hashlib import sha256
from struct import iter_unpack, pack

from . import core
from scriptneko.sdk import Document, FormatError, Unit

from .glyphs import alphabet, encode_target


FORMAT = 'resource_ever17_sc3:supplemental-sc3-ui'
CONFIG = {'variant': 'ever17-18121027-startup-system-message-v1'}
STOCK = '61bd03ebf3a8f897ac7186532d6edbca898dc03c9118b6ec0b5c7854181ad9e5'
PREFIX = '0116c3d87a1ec139d13a3f763c9700bc110c683518b413c9cfc7ffcf2b53f0cb'
TABLE = (37844, 37880)
CALLS = (23939, 23944, 23949, 24551, 24556, 24561, 29700, 29705, 29710)
KINDS = ('message', 'choice', 'choice') * 3


def pin(raw):
    return sha256(raw).hexdigest()


def fail(code):
    raise FormatError(code, 'Unsupported or inconsistent Ever17 startup UI')


def check_calls(raw):
    for slot, location in enumerate(CALLS):
        mode = 3 if KINDS[slot] == 'message' else 4
        if raw[location:location + 5] != bytes((0, 0x43, mode)) + pack('<H', slot):
            fail('startup_ui_native_selector')
    for beginning in CALLS[::3]:
        if raw[beginning - 3:beginning] != b'\x00\x43\x00':
            fail('startup_ui_native_initialization')


def project(raw, checkpoint):
    if type(raw) is not bytes or not TABLE[1] < len(raw) <= 1024**2:
        fail('startup_ui_member_extent')
    if pin(raw[:TABLE[0]]) != PREFIX:
        fail('startup_ui_build_changed')
    check_calls(raw)
    try:
        script = core.scan(raw, check=checkpoint)
    except core.SC3Error:
        fail('startup_ui_invalid_index')
    index = script.index
    if (index.table_start, index.table_end) != TABLE or len(index.strings) != len(CALLS):
        fail('startup_ui_table_shape')
    known, _ = alphabet()
    units, selectors = {}, {}
    for row, region in zip(index.strings, script.regions):
        if row.aliases != (row.owner,) or tuple(token.kind for token in region.tokens) != ('text', 'terminator'):
            fail('startup_ui_region_shape')
        text, terminator = region.tokens
        if terminator.opcode != 255:
            fail('startup_ui_region_terminator')
        ordinals = tuple(value - 0x8000 for value, in iter_unpack('>H', raw[text.start:text.end]))
        if any(not 0 <= code < 7424 for code in ordinals):
            fail('startup_ui_glyph_bounds')
        key = f'sc3-ui:{row.owner}'
        source = ''.join(known.get(code, f'⟦JPMES:{code:04X}⟧') for code in ordinals)
        units[row.owner] = Unit(key, source, order=row.owner)
        selectors[key] = (row.owner, tuple(code for code in ordinals if code not in known))
    return script, tuple(units[slot] for slot in range(len(CALLS))), selectors


class Ever17StartupSc3:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.checkpoint = cancellation.check if cancellation else lambda: None

    def validate_config(self, config):
        if not isinstance(config, Mapping) or config != CONFIG:
            fail('explicit_startup_ui_config_required')

    def parse(self, raw, config):
        self.validate_config(config)
        script, units, _ = project(raw, self.checkpoint)
        return Document(FORMAT, raw, units, script.digest)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('startup_ui_snapshot')
        script, units, selectors = project(document.raw, self.checkpoint)
        if document != Document(FORMAT, document.raw, units, script.digest) or document.state != script.digest:
            fail('startup_ui_snapshot')
        if any(key not in selectors for key in translations):
            fail('startup_ui_unknown_key')
        replacements = {}
        for unit in units:
            self.checkpoint()
            target = translations.get(unit.key, unit.source)
            if target != unit.source:
                slot, held = selectors[unit.key]
                replacements[slot] = encode_target(target, held) + b'\xff'
        return core.append_strings(document.raw, script, replacements, check=self.checkpoint)
