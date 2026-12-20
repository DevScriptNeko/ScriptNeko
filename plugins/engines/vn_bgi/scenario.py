# SPDX-License-Identifier: GPL-3.0-only
"""Strict observed V1 instruction framing and literal0140 message projection.

Format facts: arcusmaximus/VNTranslationTools commit
36fbe909d02f2e9bb187443e03e2df595f56bfec, EthornellV1Disassembler.cs
and EthornellScript.cs (MIT). Numeric arities below are an independently
written closed subset observed in qualified samples, not a copied opcode
expression. No instruction is executed. Names, choices, markup and system
scripts are not translated. CP932 is strict; no font/codepage workaround.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import struct
import unicodedata

from scriptneko.sdk import Document, FormatError, GameAssetError, Unit
from . import dsc
from .archive import _canonical_equal

MAGIC = b'BurikoCompiledScriptVer1.00\0'
VARIANT = 'bgi1-literal0140-cp932-v1'
OPAQUE_VARIANT = 'bgi1-literal0140-cp932-opaque-v1'
SUFFIX_VARIANT = 'bgi1-literal0140-cp932-suffix-v1'
OPAQUE_SUFFIX_VARIANT = 'bgi1-literal0140-cp932-opaque-suffix-v1'
CONFIG = {'variant': VARIANT, 'envelope': 'dsc1'}
MAX_BYTES = 64 * 1024**2
MAX_TEXT = 1000000
MAX_UNITS = 100000
MAX_PROJECTED_CHARACTERS = 16 * 1024**2
MAX_TRANSLATION_CHARACTERS = 16 * 1024**2
MAX_SPEAKER_CHARACTERS = 256
MAX_OPAQUE_SUFFIX = 4096
# Numeric arities must be declared by the pinned primary source and observed
# at validated instruction boundaries in the qualified corpus. This sparse
# closed set does not imply that intervening opcode numbers have zero operands.
SCALAR = frozenset((0x00, 0x02, 0x08, 0x09, 0x0a, 0x17, 0x19, 0x3f))
NONARY = frozenset((
    0x010, 0x011, 0x016, 0x018, 0x01a, 0x01b, 0x01c, 0x01d,
    0x01e, 0x01f, 0x020, 0x021, 0x022, 0x023, 0x024, 0x025,
    0x026, 0x028, 0x029, 0x02b, 0x030, 0x031, 0x032, 0x033,
    0x034, 0x035, 0x038, 0x039, 0x03a, 0x080, 0x081, 0x090,
    0x091, 0x092, 0x094, 0x095, 0x098, 0x099, 0x0a0, 0x0a8,
    0x0aa, 0x0ac, 0x0e0, 0x0e1, 0x0e2, 0x0e3, 0x0e4, 0x0e5,
    0x0e6, 0x0e7, 0x0e8, 0x0eb, 0x0f0, 0x0f3, 0x0f4, 0x0f6,
    0x0f7, 0x0f9, 0x0fb, 0x0fe, 0x100, 0x107, 0x108, 0x109,
    0x10b, 0x10e, 0x110, 0x111, 0x118, 0x119, 0x11b, 0x11e,
    0x11f, 0x120, 0x128, 0x136, 0x137, 0x138, 0x139, 0x13a,
    0x13b, 0x13c, 0x13d, 0x13e, 0x13f, 0x140, 0x149, 0x14a,
    0x14d, 0x150, 0x151, 0x152, 0x153, 0x157, 0x160, 0x164,
    0x169, 0x16a, 0x16c, 0x170, 0x171, 0x174, 0x17e, 0x180,
    0x181, 0x184, 0x185, 0x186, 0x187, 0x188, 0x18f, 0x190,
    0x191, 0x194, 0x195, 0x196, 0x197, 0x19d, 0x1a0, 0x1a2,
    0x1a3, 0x1a4, 0x1a6, 0x1a8, 0x1aa, 0x1ac, 0x1bf, 0x208,
    0x20a, 0x210, 0x222, 0x225, 0x226, 0x228, 0x229, 0x22a,
    0x230, 0x231, 0x232, 0x233, 0x234, 0x235, 0x236, 0x237,
    0x242, 0x244, 0x245, 0x248, 0x24c, 0x24d, 0x24e, 0x25e,
    0x25f, 0x260, 0x261, 0x262, 0x266, 0x280, 0x281, 0x284,
    0x288, 0x289, 0x290, 0x2a0, 0x2c0, 0x2c1, 0x2c3, 0x2c5,
    0x2c6, 0x2c8, 0x2cb, 0x2cd, 0x2ce, 0x2cf, 0x2d0, 0x2d2,
    0x2d8, 0x2dc, 0x2df, 0x2e0, 0x2e1, 0x2e2, 0x2e7, 0x2f1,
    0x2f3, 0x2f4, 0x2fa, 0x2fc, 0x2fd, 0x300, 0x306, 0x308,
    0x340, 0x348, 0x351, 0x352, 0x353, 0x358, 0x380, 0x388,
    0x390, 0x391, 0x393, 0x394, 0x3af, 0x3c0, 0x3c1, 0x3c2,
    0x3c5, 0x3c6, 0x3c8, 0x3c9, 0x3d0, 0x3d2, 0x3d4, 0x3d6,
    0x3d8, 0x400, 0x402, 0x404, 0x405, 0x410, 0x444,
))
OPAQUE_CHARACTERS = frozenset('<>&\\[]{}%$@')


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Span:
    key: str
    operand: int
    prefix: bytes
    suffix: bytes


@dataclass(frozen=True)
class Snapshot:
    configuration: tuple
    script: bytes
    envelope: object
    code_base: int
    code_end: int
    spans: tuple
    opaque_messages: int


def _literal(text):
    return not any(char in OPAQUE_CHARACTERS or unicodedata.category(char).startswith('C')
                   for char in text)


class BgiScenario:
    api_version = 1
    format_id = 'vn_bgi:scenario1'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'envelope'}
                or any(type(key) is not str or type(value) is not str for key, value in config.items())
                or config['variant'] not in (VARIANT, OPAQUE_VARIANT, SUFFIX_VARIANT, OPAQUE_SUFFIX_VARIANT)
                or config['envelope'] not in ('dsc1', 'plain')):
            fail('config', 'Select the explicit observed V1 CP932 message subset and native envelope')

    def layout(self, script, *, allow_opaque_strings=False):
        if not 44 <= len(script) <= MAX_BYTES or script[:28] != MAGIC:
            fail('variant', 'Only explicit BurikoCompiledScriptVer1.00 is supported')
        header_size = struct.unpack_from('<I', script, 28)[0]
        base = 28 + header_size
        if not 12 <= header_size <= 1024**2 or base > len(script) - 4 or base % 16:
            fail('header', 'V1 header extent or alignment is outside the observed subset')
        position = 32

        def integer():
            nonlocal position
            if position + 4 > base:
                fail('header', 'V1 header scalar is truncated')
            value = struct.unpack_from('<I', script, position)[0]
            position += 4
            return value

        def name():
            nonlocal position
            stop = script.find(b'\0', position, min(base, position + 1025))
            if stop < position:
                fail('header', 'V1 header name is unterminated or oversized')
            try:
                script[position:stop].decode('cp932', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'V1 header names require CP932') from error
            position = stop + 1

        namespaces = integer()
        if namespaces > 10000:
            fail('limit', 'V1 namespace count exceeds its budget')
        for _ in range(namespaces):
            self.check()
            name()
        labels = integer()
        if labels > MAX_UNITS:
            fail('limit', 'V1 exported label count exceeds its budget')
        code_targets = []
        for _ in range(labels):
            self.check()
            name()
            code_targets.append(integer())
        if not 0 <= base - position < 16 or any(script[position:base]):
            fail('header', 'Only exact zero header alignment is admitted')
        position, largest = base, max(code_targets, default=0)
        instructions, string_targets = [], []
        while position + 4 <= len(script):
            self.check()
            relative = position - base
            opcode = struct.unpack_from('<I', script, position)[0]
            position += 4
            if opcode in NONARY:
                amount = 0
            elif opcode in SCALAR or opcode in (1, 3):
                amount = 1
            elif opcode == 0x7f:
                amount = 2
            else:
                fail('opcode', 'V1 contains an opcode outside the closed observed grammar')
            if position + amount * 4 > len(script):
                fail('truncated', 'V1 instruction operand is truncated')
            values = struct.unpack_from('<' + 'i' * amount, script, position) if amount else ()
            if opcode == 1:
                code_targets.append(values[0])
                largest = max(largest, values[0])
            if opcode in (3, 0x7f):
                string_targets.append(values[0])
            position += amount * 4
            instructions.append((relative, opcode, values))
            if len(instructions) > 1000000:
                fail('limit', 'V1 instruction count exceeds its budget')
            if opcode in (0x1b, 0xf4) and position - base > largest:
                break
        else:
            fail('structure', 'V1 has no complete terminal instruction boundary')
        end = position - base
        starts = {item[0] for item in instructions}
        if any(target not in starts for target in code_targets):
            fail('address', 'V1 code target does not identify an instruction start')
        strings, retained = {}, 0
        for target in set(string_targets):
            self.check()
            if not end <= target < len(script) - base:
                fail('address', 'V1 string target overlaps code or lies outside its source')
            stop = script.find(b'\0', base + target, min(len(script), base + target + MAX_TEXT + 1))
            if stop < base + target:
                fail('string', 'V1 literal string is unterminated or oversized')
            raw = script[base + target:stop]
            retained += len(raw)
            if retained > MAX_BYTES:
                fail('limit', 'V1 aggregate referenced string bytes exceed64MiB')
            try:
                text = raw.decode('cp932', errors='strict')
            except UnicodeError as error:
                if not allow_opaque_strings:
                    raise FormatError('encoding', 'V1 referenced strings require strict CP932') from error
                text = None
            strings[target] = (raw, text)
        return base, end, instructions, strings, frozenset(code_targets)

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            fail('limit', 'V1 native document exceeds64MiB')
        envelope = None
        if config['envelope'] == 'dsc1':
            try:
                envelope = dsc.decode(raw, self.cancellation)
            except GameAssetError as error:
                raise FormatError(error.code, str(error)) from error
            script = envelope.data
        else:
            script = raw
        base, end, instructions, strings, code_targets = self.layout(
            script, allow_opaque_strings=config['variant'] in (OPAQUE_VARIANT, OPAQUE_SUFFIX_VARIANT))
        units, spans, opaque, projected_characters = [], [], 0, 0
        for number, (relative, opcode, _) in enumerate(instructions):
            if opcode != 0x140:
                continue
            self.check()
            if not number or instructions[number - 1][1] != 3 or relative in code_targets:
                opaque += 1
                continue
            original, text = strings[instructions[number - 1][2][0]]
            if text is None:
                opaque += 1
                continue
            # Repeated references to one native string still consume aggregate
            # projection work/data. Charge before literal scans or trimming.
            projected_characters += len(text)
            if projected_characters > MAX_PROJECTED_CHARACTERS:
                fail('limit', 'V1 projected message/context characters exceed16Mi')
            if not text:
                opaque += 1
                continue
            literal = text
            if not _literal(text):
                if config['variant'] not in (SUFFIX_VARIANT, OPAQUE_SUFFIX_VARIANT):
                    opaque += 1
                    continue
                stop = len(text.rstrip(' <'))
                suffix = text[stop:]
                # This is a fixed, untouched suffix of an already established
                # literal message operand. Its '<' bytes are never interpreted
                # as markup, stripped from native output, or supplied by a
                # translation. No general inline grammar is inferred.
                literal = text[:stop]
                if (not literal or '<' not in suffix or len(suffix) > MAX_OPAQUE_SUFFIX
                        or not _literal(literal)):
                    opaque += 1
                    continue
            core = literal.strip(' \u3000')
            if not core:
                opaque += 1
                continue
            left = len(literal) - len(literal.lstrip(' \u3000'))
            right = len(literal.rstrip(' \u3000'))
            prefix_size = len(text[:left].encode('cp932', errors='strict'))
            suffix_size = len(text[right:].encode('cp932', errors='strict'))
            key = f'message-{relative:08x}'
            # The exact immediate push operand is patched, so aliased strings
            # elsewhere, including names/filenames, retain their old addresses.
            spans.append(Span(key, base + relative - 4, original[:prefix_size],
                              original[len(original) - suffix_size:] if suffix_size else b''))
            # The primary message call consumes message, then optional name.
            # Adjacent literal pushes establish that context only when entry at
            # the second push/call cannot skip the name. The name is never an
            # editable span and its original operand/string bytes stay intact.
            speaker = None
            if (number >= 2 and instructions[number - 2][1] == 3
                    and instructions[number - 1][0] not in code_targets):
                candidate = strings[instructions[number - 2][2][0]][1]
                if candidate and len(candidate) <= MAX_SPEAKER_CHARACTERS:
                    projected_characters += len(candidate)
                    if projected_characters > MAX_PROJECTED_CHARACTERS:
                        fail('limit', 'V1 projected message/context characters exceed16Mi')
                    if _literal(candidate):
                        speaker = candidate.strip(' \u3000') or None
            units.append(Unit(key, core, speaker=speaker, order=len(units)))
            if len(units) > MAX_UNITS:
                fail('limit', 'V1 message count exceeds100000')
        state = Snapshot(tuple(sorted(config.items())), script, envelope, base, end, tuple(spans), opaque)
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'V1 rendering requires its original document and text mapping')
        checked = self.parse(document.raw, config)
        if not _canonical_equal(document, checked):
            fail('snapshot', 'V1 public/private snapshot fields changed')
        known = {unit.key: unit.source for unit in checked.units}
        frozen, translation_characters = {}, 0
        for key, text in translations.items():
            if type(key) is not str or key not in known or key in frozen:
                fail('unknown_key', 'V1 translation key is absent or duplicated')
            if type(text) is not str:
                fail('text', 'V1 replacement must be a plain literal string')
            translation_characters += len(text)
            if translation_characters > MAX_TRANSLATION_CHARACTERS:
                fail('limit', 'V1 aggregate proposed translation characters exceed16Mi')
            if (not text or len(text) > MAX_TEXT
                    or text != text.strip(' \u3000') or not _literal(text)):
                fail('text', 'V1 replacement must be one nonempty plain literal without markup or controls')
            frozen[key] = text
        state, payload = checked.state, None
        for span in state.spans:
            text = frozen.get(span.key, known[span.key])
            if text == known[span.key]:
                continue
            self.check()
            try:
                native = span.prefix + text.encode('cp932', errors='strict') + span.suffix + b'\0'
            except UnicodeError as error:
                raise FormatError('encoding', 'V1 replacement is not representable in CP932') from error
            if payload is None:
                payload = bytearray(state.script)
            if len(payload) + len(native) > MAX_BYTES:
                fail('limit', 'V1 appended strings exceed64MiB')
            relative = len(payload) - state.code_base
            if relative > 0x7fffffff:
                fail('address', 'V1 appended string address exceeds its signed field')
            struct.pack_into('<i', payload, span.operand, relative)
            payload.extend(native)
        if payload is None:
            return checked.raw
        result = bytes(payload)
        if state.envelope is not None:
            try:
                result = dsc.encode(state.envelope, result, self.cancellation)
            except GameAssetError as error:
                raise FormatError(error.code, str(error)) from error
        if len(result) > MAX_BYTES:
            fail('limit', 'V1 changed native document exceeds64MiB')
        reparsed = self.parse(result, config)
        desired = tuple((unit.key, frozen.get(unit.key, unit.source), unit.speaker) for unit in checked.units)
        if tuple((unit.key, unit.source, unit.speaker) for unit in reparsed.units) != desired:
            fail('structure', 'V1 replacement changed message identity or literal selection')
        return result
