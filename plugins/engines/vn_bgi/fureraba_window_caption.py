# SPDX-License-Identifier: GPL-3.0-only
"""Exact Fureraba window caption at the native V1 0x013f call."""

from dataclasses import replace
from hashlib import sha256
from struct import pack_into, unpack_from

from scriptneko.sdk import Document, Unit

from .scenario import BgiScenario, OPAQUE_SUFFIX_VARIANT, Span, _literal, fail


FORMAT = 'vn_bgi:scenario1-fureraba-window-caption'
KEY = 'window-caption-00000084'
CONFIG = {'variant': 'bgi1-fureraba-window-caption-v1', 'envelope': 'dsc1'}
STOCK_SHA256 = 'c606e041c4f3ba0280485a0b8127c6f15f5e79c40d2b3d9493bc5c5b3e2ad9c3'
SCRIPT_SHA256 = '08964fa32d6d0d9b7015848e968539b057ba22421b0b59ccd13834c611413a80'
STOCK_SIZE, BASE, OPERAND, STOCK_POINTER = 3579, 64, 184, 3038
MAX_BODY = 126


def caption(text):
    return (type(text) is str and 0 < len(text) <= MAX_BODY and text.isascii()
            and text.isprintable() and text == text.strip() and _literal(text))


class FurerabaWindowCaption(BgiScenario):
    format_id = FORMAT

    def validate_config(self, config):
        if config != CONFIG:
            fail('configuration', 'Fureraba caption requires its exact DSC1 variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > 16384:
            fail('capacity', 'Fureraba caption exceeds the qualified carrier size')
        stock_config = {'variant': OPAQUE_SUFFIX_VARIANT, 'envelope': 'dsc1'}
        baseline = BgiScenario(self.cancellation).parse(raw, stock_config)
        state = baseline.state
        script = state.script
        if state.code_base != BASE or baseline.units or len(script) < STOCK_SIZE:
            fail('structure', 'Fureraba caption carrier is outside the verified edition')
        pointer, = unpack_from('<i', script, OPERAND)
        if len(script) == STOCK_SIZE:
            if sha256(script).hexdigest() != SCRIPT_SHA256 or sha256(raw).hexdigest() != STOCK_SHA256:
                fail('structure', 'Fureraba caption stock bytes differ from the verified edition')
            start = BASE + STOCK_POINTER
            tail = script[start:script.index(0, start) + 1]
        else:
            if len(script) > STOCK_SIZE + MAX_BODY + 2 or pointer != STOCK_SIZE - BASE:
                fail('structure', 'Fureraba caption has an invalid appended address or length')
            recovered = bytearray(script[:STOCK_SIZE])
            pack_into('<i', recovered, OPERAND, STOCK_POINTER)
            if sha256(recovered).hexdigest() != SCRIPT_SHA256:
                fail('structure', 'Fureraba caption changed immutable scenario bytes')
            tail = script[STOCK_SIZE:]
        if not tail.endswith(b' \0') or not tail[:-2].isascii() or not caption(tail[:-2].decode('ascii')):
            fail('text', 'Fureraba caption must be a bounded printable ASCII label')
        unit = Unit(KEY, tail[:-2].decode('ascii'), order=0)
        updated = replace(state, configuration=tuple(sorted(config.items())),
                          spans=(Span(KEY, OPERAND, b'', b' '),))
        return Document(self.format_id, raw, (unit,), updated)

    def render(self, document, translations, config):
        if any(not caption(value) for value in translations.values()):
            fail('text', 'Fureraba caption must be a bounded printable ASCII label')
        return super().render(document, translations, config)


def verify_native_change(stock, edited):
    codec = FurerabaWindowCaption()
    before = codec.parse(stock, CONFIG)
    after = codec.parse(edited, CONFIG)
    return (before.units[0].source != after.units[0].source
            and codec.render(before, {KEY: after.units[0].source}, CONFIG) == edited)
