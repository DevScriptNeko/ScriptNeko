# SPDX-License-Identifier: GPL-3.0-only
"""Bounded NG clear event strings inside the ordinary System BRA carrier."""

from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from plugins.vn_spirit_hunter_ng_bra import ng_bra_archive as bra


ARCHIVE = 'vn_spirit_hunter_ng_bra:clear-event-system'
FORMAT = 'vn_spirit_hunter_ng_bra:clear-event-cp932'
CONFIG = {'variant': 'spirit-hunter-ng-clear-event-byte-preserving-v1'}
FILES = frozenset(('event_script.dat', 'event_mazeevent.dat'))
ROW = Struct('<II')
COMMAND = Struct('<HHI')
CONTROLS = re.compile(r'@(?:-?1r)|[＄＂「」【】]')
MAX_BODY = 32 * 1024**2
MAX_STRING = 512


@dataclass(frozen=True)
class Field:
    key: str
    begin: int
    end: int
    text: str
    controls: tuple[tuple[int, str], ...]


def fail(code, message):
    raise FormatError(code, message)


def fields(raw):
    if type(raw) is not bytes or not ROW.size <= len(raw) <= MAX_BODY:
        fail('variant', 'Expected a bounded native NG event table')
    outer = 0
    events = set()
    result = []
    while outer < len(raw):
        if outer + ROW.size > len(raw):
            fail('variant', 'Truncated NG event directory row')
        identity, width = ROW.unpack_from(raw, outer)
        begin = outer + ROW.size
        end = begin + width
        outer = (end + 3) & ~3
        if identity in events or width < ROW.size or outer > len(raw):
            fail('variant', 'NG event bounds or identity differ')
        events.add(identity)
        extent, state = ROW.unpack_from(raw, begin)
        # The outer record stays byte-for-byte intact when its inner state is opaque.
        if state != 0xffffffff or extent != width - ROW.size:
            continue
        cursor = begin + ROW.size
        order = 0
        while cursor < end:
            if cursor + COMMAND.size > end:
                fail('variant', 'Truncated command in a clear NG event')
            opcode, ordinal, size = COMMAND.unpack_from(raw, cursor)
            first = cursor + COMMAND.size
            cursor = first + size
            if size % 4 or cursor > end:
                fail('variant', 'Clear NG command bounds differ')
            key = f'{identity:08x}:{order}:{ordinal}:{opcode:04x}'
            order += 1
            if opcode not in (0x37, 0x38):
                continue
            original, nul, tail = raw[first:cursor].partition(b'\0')
            if not nul or len(tail) > 3 or any(tail) or len(original) > MAX_STRING:
                fail('variant', 'Unexpected termination in a clear NG string')
            try:
                text = original.decode('cp932')
            except UnicodeError as error:
                raise FormatError('encoding', 'Invalid CP932 in a clear NG string') from error
            if not text.strip() or text.lstrip('　 ').startswith('※'):
                continue
            if not valid_text(text):
                fail('variant', 'The clear NG field uses an unqualified control')
            result.append(Field(key, first, first+len(original), text, signature(text)))
    return tuple(result)


def signature(text):
    return tuple((len(text[:match.start()].encode('cp932')), match[0]) for match in CONTROLS.finditer(text))


def valid_text(text):
    return (type(text) is str and 0 < len(text) <= MAX_STRING and bool(text.strip())
            and all(ord(ch) >= 32 and ord(ch) != 127 for ch in text)
            and '@' not in CONTROLS.sub('', text) and not text.lstrip('　 ').startswith('※'))


class ClearEventText:
    format_id = FORMAT
    api_version = 1
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact clear NG event-text variant')

    def parse(self, raw, config):
        self.validate_config(config)
        entries = fields(raw)
        units = tuple(Unit(row.key, row.text, order=order) for order,row in enumerate(entries))
        return Document(FORMAT, raw, units, entries)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != FORMAT or not isinstance(translations, Mapping):
            fail('contract', 'Expected a clear NG text document and replacement mapping')
        original = self.parse(document.raw, config)
        if original.units != document.units or original.state != document.state:
            fail('identity', 'Clear NG event identities changed')
        indexed = {row.key:row for row in original.state}
        if not set(translations) <= indexed.keys():
            fail('key', 'Unknown clear NG text field')
        changed = bytearray(document.raw)
        for key,text in translations.items():
            row = indexed[key]
            if text == row.text:
                continue
            if not valid_text(text):
                fail('controls', 'Keep the clear NG text controls and nonblank content')
            try:
                encoded = text.encode('cp932')
            except UnicodeError as error:
                raise FormatError('encoding', 'Replacement text is outside the CP932 map') from error
            if len(encoded) != row.end-row.begin or signature(text) != row.controls:
                fail('controls', 'Preserve the encoded field width and control-byte positions')
            changed[row.begin:row.end] = encoded
        return bytes(changed)


class ClearEventArchive:
    codec_id = ARCHIVE
    api_version = 1
    batch_read_api_version = 1
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the exact NG system event variant')

    def inspect(self, source, config):
        self.validate_config(config)
        state = bra.index(source, system=True)
        entries = tuple(row for row in state.entries if row.name in FILES)
        if len(entries) != len(FILES) or {row.name for row in entries} != FILES:
            raise GameAssetError('variant', 'Expected both native NG system event tables')
        return ArchiveIndex(ARCHIVE, tuple(ArchiveMember(row.key, row.name, row.native) for row in entries), (state, entries))

    def checked(self, source, prior, config):
        current = self.inspect(source, config)
        if current != prior:
            raise GameAssetError('snapshot', 'The NG System archive changed')
        return current.state

    def read_member(self, source, prior, key, output, config):
        self.read_members(source, prior, (key,), lambda _: nullcontext(output), config)

    def read_members(self, source, prior, keys, open_output, config):
        _, entries = self.checked(source, prior, config)
        available = {entry.key:entry for entry in entries}
        if type(keys) is not tuple or len(keys) != len(set(keys)) or not set(keys) <= available.keys():
            raise GameAssetError('contract', 'Expected distinct admitted NG event members')
        for key in keys:
            data = bra.body(source, available[key])
            with open_output(key) as output:
                if output is source or bra.length(output) or output.write(data) != len(data):
                    raise GameAssetError('stream', 'Expected an empty NG event member output')
        self.checked(source, prior, config)

    def rebuild(self, source, prior, replacements, output, config):
        state, entries = self.checked(source, prior, config)
        available = {entry.key:entry for entry in entries}
        if not set(replacements) <= available.keys():
            raise GameAssetError('contract', 'Only admitted NG event members can be replaced')
        updates = {}
        codec = ClearEventText()
        for key,stream in replacements.items():
            original = bra.body(source, available[key])
            if stream is source or stream is output or bra.length(stream) != len(original):
                raise GameAssetError('stream', 'Expected an independent unchanged-width NG event stream')
            stream.seek(0)
            written = bra.read(stream, len(original))
            if written == original:
                continue
            initial, revised = (codec.parse(raw, config) for raw in (original, written))
            if [unit.key for unit in initial.units] != [unit.key for unit in revised.units]:
                raise GameAssetError('identity', 'Native NG clear field identities changed')
            edits = {b.key:b.source for a,b in zip(initial.units, revised.units, strict=True) if a.source != b.source}
            if codec.render(initial, edits, config) != written:
                raise GameAssetError('identity', 'The NG native export alters bytes outside the qualified text fields')
            updates[key] = written
        bra.rebuild(source, state, updates, output, system=True)
