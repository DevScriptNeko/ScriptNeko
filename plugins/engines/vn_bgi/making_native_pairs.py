# SPDX-License-Identifier: GPL-3.0-only
"""Making*Lovers, exact Windows EN text edition. Preserve engine glyph pairs."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack_into
import re

from scriptneko.sdk import Document, Unit

from . import dsc
from .archive import _canonical_equal
from .literal_runs import BgiLiteralRuns, Run, Message, OPAQUE_VARIANT
from .making_choice import MakingChoiceCodec, SPACE
from .making_choice_glyph import MakingChoiceGlyphCodec
from .scenario import (BgiScenario, MAX_BYTES, MAX_PROJECTED_CHARACTERS, MAX_TEXT,
                       MAX_TRANSLATION_CHARACTERS, MAX_SPEAKER_CHARACTERS, MAX_UNITS, _literal, fail)
from .strict_line_feed import BgiStrictLineFeedRuns


BASES = {cls.format_id: cls for cls in
         (BgiLiteralRuns, BgiStrictLineFeedRuns, MakingChoiceCodec, MakingChoiceGlyphCodec)}
PAIRS = (b'\xf5\x01', b'\xf0\x16')
TILDE = b'\xfd_'


@dataclass(frozen=True)
class Snapshot:
    previous: Document
    fixed: tuple
    messages: tuple


def _spans(raw, at):
    """Only allow the two exact witnessed non-CP932 pairs. Never decode their meaning."""
    parts, found = [], False
    start = pos = 0

    def append(end):
        value = raw[start:end]
        try:
            text = value.decode('cp932')
            if text.encode('cp932') != value or not _literal(text):
                return False
            core = text.strip(SPACE)
            if core:
                left = start + len(text[:len(text) - len(text.lstrip(SPACE))].encode('cp932'))
                key = f'message-{at:08x}-pair-{len(parts):03d}'
                parts.append((Run(key, left, left + len(core.encode('cp932'))), core))
            return True
        except UnicodeError:
            return False

    while pos < len(raw):
        if raw[pos] < 0x80:
            pos += 1
            continue
        pair = raw[pos:pos + 2]
        if pair in PAIRS or pair == TILDE:
            found |= pair in PAIRS
            if not append(pos):
                return ()
            start = pos + 2
        elif len(pair) != 2 or not (0x81 <= pair[0] <= 0x9f or 0xe0 <= pair[0] <= 0xef):
            return ()
        pos += 2
    if not found or not append(max(start, len(raw.rstrip(b' <')))):
        return ()
    return tuple(parts)


def _prefixes(previous):
    # Older CP932 projections split FD 5F as a private-use byte and an underscore.
    # Retain this complete two-byte glyph even if followed by ordinary spacing.
    state = previous.state
    while not hasattr(state, 'spans'):
        for item in (*getattr(state, 'messages', ()), *getattr(state, 'labels', ())):
            for run in (item.runs if isinstance(item, Message) else item.spans):
                if run.start and item.original[run.start-1:run.start+1] == TILDE:
                    part = item.original[run.start:run.stop].decode('cp932')
                    tail = part[1:].lstrip(SPACE)
                    yield run.key, part[:len(part) - len(tail)]
        state = (state.prior if hasattr(state, 'prior') else state.inner).state


def _safe(value):
    if (type(value) is not str or not value or len(value) > MAX_TEXT
            or value.strip(SPACE) != value or not _literal(value)):
        fail('text', 'Use plain text without inserted control bytes or markup')
    try:
        # This build treats every first byte >= 81h as a pair, including
        # bytes otherwise used by CP932 for single-byte halfwidth katakana.
        encoded = value.encode('cp932')
        if encoded.decode('cp932') != value or any(
                len(c.encode('cp932')) == 1 and ord(c) >= 128 for c in value):
            fail('encoding', 'Target does not round-trip through the reviewed text reader')
        return encoded
    except UnicodeError:
        fail('encoding', 'Target must use directly encodable CP932 text')



def group_roles(ops, strings, targets):
    """Use a literal group label as-is, never assign it to one person."""
    result = {}
    for i, (offset, op, _) in enumerate(ops):
        if (op != 0x140 or i < 2 or ops[i - 1][1] != 3 or ops[i - 2][1] != 3
                or offset in targets or ops[i - 1][0] in targets):
            continue
        _, who = strings[ops[i - 2][2][0]]
        if not who or len(who) > MAX_SPEAKER_CHARACTERS or ' & ' not in who:
            continue
        name = who.strip(SPACE)
        labels = name.split(' & ')
        if len(labels) in (2, 3) and all(re.fullmatch(r"[A-Za-z]+(?:[ '][A-Za-z]+)*(?:\(firstname\))?", label)
                                         for label in labels):
            result[f'message-{offset:08x}'] = name
    return result

class MakingNativePairs:
    api_version, version = 1, '1.0.0'
    format_id = 'vn_bgi:scenario1-making-pairs'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or type(config.get('base_format')) is not str
                or config['base_format'] not in BASES or config.get('envelope') != 'dsc1'):
            fail('config', 'Select a reviewed Making*Lovers DSC1 base')
        inner = dict(config)
        BASES[inner.pop('base_format')]().validate_config(inner)

    def parse(self, raw, config):
        self.validate_config(config)
        inner = dict(config)
        previous = BASES[inner.pop('base_format')](self.cancellation).parse(raw, inner)
        script = dsc.decode(raw, self.cancellation).data
        base, _, ops, strings, targets = BgiScenario(self.cancellation).layout(script, allow_opaque_strings=True)
        groups = group_roles(ops, strings, targets)
        fixed = dict(_prefixes(previous))
        units = []
        for u in previous.units:
            prefix = fixed.get(u.key, '')
            if not u.source.startswith(prefix):
                fail('structure', 'Native pair marker drift')
            if len(u.source) > len(prefix):
                speaker = u.speaker or groups.get(u.key.partition('-part-')[0])
                units.append(Unit(u.key, u.source[len(prefix):], speaker=speaker, order=len(units)))
        used = sum(len(u.source) + len(u.speaker or '') for u in units)
        if used > MAX_PROJECTED_CHARACTERS:
            fail('limit', 'Group role projection exceeds bounds')
        extra = []
        if config['variant'] == OPAQUE_VARIANT:
            for i, (at, op, _) in enumerate(ops):
                if op != 0x140 or not i or ops[i-1][1] != 3 or at in targets:
                    continue
                body, text = strings[ops[i-1][2][0]]
                if text is not None:
                    continue
                spans = _spans(body, at)
                if not spans:
                    continue
                speaker = groups.get(f'message-{at:08x}')
                if i >= 2 and ops[i-2][1] == 3 and ops[i-1][0] not in targets:
                    name = strings[ops[i-2][2][0]][1]
                    if name and len(name) <= MAX_SPEAKER_CHARACTERS and _literal(name):
                        speaker = name.strip(SPACE) or None
                for run, core in spans:
                    used += len(core) + len(speaker or '')
                    if used > MAX_PROJECTED_CHARACTERS or len(units) >= MAX_UNITS:
                        fail('limit', 'Native text projection exceeds bounds')
                    units.append(Unit(run.key, core, speaker=speaker, order=len(units)))
                extra.append(Message(base + ops[i-1][0] + 4, body, tuple(run for run, _ in spans)))
        return Document(self.format_id, raw, tuple(units), Snapshot(previous, tuple(fixed.items()), tuple(extra)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'Supply the parsed native document and a target mapping')
        config = dict(config)
        parsed = self.parse(document.raw, config)
        if not _canonical_equal(parsed, document):
            fail('snapshot', 'Native pair snapshot changed')
        sources = {u.key: u.source for u in parsed.units}
        changes, seen, size = {}, set(), 0
        for key, value in translations.items():
            if type(key) is not str or key not in sources or key in seen:
                fail('unknown_key', 'Absent or duplicate native text field')
            seen.add(key)
            _safe(value)
            size += len(value)
            if size > MAX_TRANSLATION_CHARACTERS:
                fail('limit', 'Native text update exceeds the editing budget')
            if value != sources[key]:
                changes[key] = value
        if not _canonical_equal(parsed, document):
            fail('snapshot', 'Native pair snapshot changed during callbacks')
        if not changes:
            return document.raw
        old = parsed.state.previous
        fixed = dict(parsed.state.fixed)
        existing = {u.key: fixed.get(u.key, '') + changes[u.key] for u in old.units if u.key in changes}
        merged = document.raw
        if existing:
            local = dict(config)
            writer = BASES[local.pop('base_format')](self.cancellation)
            merged = writer.render(old, existing, local)
        touched = [m for m in parsed.state.messages if any(run.key in changes for run in m.runs)]
        if touched:
            envelope = dsc.decode(merged, self.cancellation)
            script = bytearray(envelope.data)
            base = BgiScenario(self.cancellation).layout(bytes(script), allow_opaque_strings=True)[0]
            for m in touched:
                at, parts = 0, []
                for run in m.runs:
                    parts.append(m.original[at:run.start])
                    parts.append(changes[run.key].encode('cp932') if run.key in changes else m.original[run.start:run.stop])
                    at = run.stop
                body = b''.join((*parts, m.original[at:]))
                if len(body) > MAX_TEXT or len(script) + len(body) + 1 > MAX_BYTES:
                    fail('limit', 'Native pair output would exceed the scenario budget')
                pack_into('<i', script, m.operand, len(script) - base)
                script.extend(body + b'\0')
            merged = dsc.encode(envelope, bytes(script), self.cancellation)
        after = self.parse(merged, config)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in parsed.units]
        if [(u.key, u.source, u.speaker) for u in after.units] != expected:
            fail('structure', 'Native pair output would change field or speaker boundaries')
        return merged
