# SPDX-License-Identifier: GPL-3.0-only
"""Explicit prose runs around retained numeric %, spaced &, and native PUA glyphs.

No separator is interpreted. Cc, undecodable operands and inline tag bodies are
opaque. The underlying verified opcode/string-pointer grammar is unchanged.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import struct
import unicodedata
from scriptneko.sdk import Document, Unit
from .archive import _canonical_equal
from .scenario import (BgiScenario, SUFFIX_VARIANT, OPAQUE_SUFFIX_VARIANT,
                       MAX_BYTES, MAX_UNITS, MAX_TEXT, MAX_PROJECTED_CHARACTERS,
                       MAX_TRANSLATION_CHARACTERS, MAX_SPEAKER_CHARACTERS,
                       MAX_OPAQUE_SUFFIX, OPAQUE_CHARACTERS, _literal, fail)
from . import dsc

VARIANT = 'bgi1-literal0140-cp932-separated-v1'
OPAQUE_VARIANT = 'bgi1-literal0140-cp932-opaque-separated-v1'
GLYPHS = frozenset(('\uf8f1', '\ue493'))


@dataclass(frozen=True)
class Run:
    key: str
    start: int
    stop: int


@dataclass(frozen=True)
class Message:
    operand: int
    original: bytes
    runs: tuple


@dataclass(frozen=True)
class Snapshot:
    configuration: tuple
    inner: Document
    messages: tuple
    opaque_messages: int


def runs(text, raw, relative):
    # A terminal '<' suffix already has a separate immutable-native contract.
    stop = len(text.rstrip(' <'))
    if '<' in text[stop:] and len(text) - stop > MAX_OPAQUE_SUFFIX:
        return ()
    body = text[:stop]
    separators = []
    for i, char in enumerate(body):
        if char in GLYPHS:
            separators.append((i, i + 1))
        elif char == '%':
            # Only a native numeric-percent shape: a decimal digit before it,
            # and spacing/punctuation/non-Latin letter or end after it. This
            # excludes printf placeholders and variable/interpolation prefixes.
            next_char = body[i + 1:i + 2]
            if (not i or unicodedata.category(body[i - 1]) != 'Nd'
                    or next_char and (unicodedata.category(next_char)[0] not in 'ZP'
                                      and unicodedata.category(next_char) != 'Lo')):
                return ()
            start = i - 1
            while start and unicodedata.category(body[start - 1]) == 'Nd':
                start -= 1
            # Preserve the existing numeric operand as well as its percent
            # marker. Replacing prose cannot turn it into a printf placeholder.
            separators.append((start, i + 1))
        elif char == '&':
            if not (i and i + 1 < len(body) and body[i - 1] == body[i + 1] == ' '):
                return ()
            separators.append((i, i + 1))
        elif char in OPAQUE_CHARACTERS or unicodedata.category(char).startswith('C'):
            return ()
    if not separators:
        return ()
    positions, cursor = [0], 0
    for char in text:
        cursor += len(char.encode('cp932', errors='strict'))
        positions.append(cursor)
    if cursor != len(raw):
        return ()
    pieces, left = [], 0
    for right, next_left in (*separators, (stop, stop)):
        part = body[left:right]
        core = part.strip(' \u3000')
        if core:
            start = left + len(part) - len(part.lstrip(' \u3000'))
            end = left + len(part.rstrip(' \u3000'))
            key = f'message-{relative:08x}-part-{len(pieces):03d}'
            pieces.append((Run(key, positions[start], positions[end]), core))
        left = next_left
    return tuple(pieces)


class BgiLiteralRuns:
    api_version, version = 1, '1.0.0'
    format_id = 'vn_bgi:scenario1-literal-runs'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'envelope'}
                or any(type(k) is not str or type(v) is not str for k, v in config.items())
                or config['variant'] not in (VARIANT, OPAQUE_VARIANT)
                or config['envelope'] not in ('dsc1', 'plain')):
            fail('config', 'Select the explicit BGI native-separator literal-run variant')

    @staticmethod
    def inner_config(config):
        return dict(variant=OPAQUE_SUFFIX_VARIANT if config['variant'] == OPAQUE_VARIANT else SUFFIX_VARIANT,
                    envelope=config['envelope'])

    def parts(self, text, raw, relative, config):
        return runs(text, raw, relative)

    def parse(self, raw, config):
        self.validate_config(config)
        config = dict(config)
        codec = BgiScenario(self.cancellation)
        inner = codec.parse(raw, self.inner_config(config))
        base, _, instructions, strings, targets = codec.layout(
            inner.state.script, allow_opaque_strings=config['variant'] == OPAQUE_VARIANT)
        ordinary = {u.key: u for u in inner.units}
        units, messages, opaque = [], [], 0
        projected = sum(len(u.source) + len(u.speaker or '') for u in inner.units)
        for n, (relative, opcode, _) in enumerate(instructions):
            if opcode != 0x140:
                continue
            self.check()
            key = f'message-{relative:08x}'
            if key in ordinary:
                u = ordinary[key]
                units.append(Unit(u.key, u.source, speaker=u.speaker, order=len(units)))
                continue
            if not n or instructions[n - 1][1] != 3 or relative in targets:
                opaque += 1
                continue
            original, text = strings[instructions[n - 1][2][0]]
            pieces = self.parts(text, original, relative, config) if text is not None else ()
            if not pieces:
                opaque += 1
                continue
            speaker = None
            if n >= 2 and instructions[n - 2][1] == 3 and instructions[n - 1][0] not in targets:
                candidate = strings[instructions[n - 2][2][0]][1]
                if candidate and len(candidate) <= MAX_SPEAKER_CHARACTERS and _literal(candidate):
                    speaker = candidate.strip(' \u3000') or None
            for run, core in pieces:
                projected += len(core) + len(speaker or '')
                if projected > MAX_PROJECTED_CHARACTERS or len(units) >= MAX_UNITS:
                    fail('limit', 'Native literal-run projection exceeds its character/unit budget')
                units.append(Unit(run.key, core, speaker=speaker, order=len(units)))
            messages.append(Message(base + relative - 4, original, tuple(p[0] for p in pieces)))
        return Document(self.format_id, raw, tuple(units),
                        Snapshot(tuple(sorted(config.items())), inner, tuple(messages), opaque))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'Native literal runs require the original document and a mapping')
        checked = self.parse(document.raw, config)
        if not _canonical_equal(document, checked):
            fail('snapshot', 'Native literal-run snapshot changed')
        known = {u.key:u.source for u in checked.units}
        frozen, count = {}, 0
        for key, value in translations.items():
            if type(key) is not str or key not in known or key in frozen:
                fail('unknown_key', 'Native literal-run target is absent or duplicated')
            if type(value) is not str:
                fail('text', 'Native literal-run targets must be plain strings')
            count += len(value)
            if count > MAX_TRANSLATION_CHARACTERS:
                fail('limit', 'Native literal-run target character budget exceeded')
            if not value or len(value) > MAX_TEXT or value != value.strip(' \u3000') or not _literal(value):
                fail('text', 'A target cannot supply native separators, controls or markup')
            try:value.encode('cp932', errors='strict')
            except UnicodeError:fail('encoding', 'Native literal-run target is not CP932')
            frozen[key] = value
        if not _canonical_equal(document, checked):
            fail('snapshot', 'Native literal-run snapshot changed during callbacks')
        state = checked.state
        ordinary = {u.key for u in state.inner.units}
        cfg = self.inner_config(dict(state.configuration))
        leaf = BgiScenario(self.cancellation)
        native = leaf.render(state.inner, {k:v for k,v in frozen.items() if k in ordinary}, cfg)
        current = leaf.parse(native, cfg)
        script = None
        for message in state.messages:
            self.check()
            if not any(frozen.get(r.key, known[r.key]) != known[r.key] for r in message.runs):
                continue
            pieces, at = [], 0
            for run in message.runs:
                pieces.append(message.original[at:run.start])
                target = frozen.get(run.key, known[run.key])
                pieces.append(message.original[run.start:run.stop] if target == known[run.key]
                              else target.encode('cp932'))
                at = run.stop
            pieces.extend((message.original[at:], b'\0'))
            replacement = b''.join(pieces)
            if script is None:script = bytearray(current.state.script)
            if len(script) + len(replacement) > MAX_BYTES:
                fail('limit', 'Native literal-run output exceeds64MiB')
            pointer = len(script) - current.state.code_base
            if pointer > 0x7fffffff:fail('address', 'Native literal-run pointer exceeds its field')
            struct.pack_into('<i', script, message.operand, pointer)
            script.extend(replacement)
        if script is not None:
            native = dsc.encode(current.state.envelope, bytes(script), self.cancellation) if cfg['envelope'] == 'dsc1' else bytes(script)
        after = self.parse(native, dict(state.configuration))
        desired = [(u.key, frozen.get(u.key, u.source), u.speaker) for u in checked.units]
        if [(u.key,u.source,u.speaker) for u in after.units] != desired:
            fail('structure', 'Native literal-run targets changed message or separator identity')
        if not _canonical_equal(document, checked):
            fail('snapshot', 'Native literal-run snapshot changed during callbacks')
        return native
