"""Editable ending staff-roll data for the pinned Windows Root Letter release.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

from .root_letter_assets import RootLetterAssets
from .root_letter_dialogue import RootLetterDialogue, VARIANT as BINL, literal
from .freeze import mapping as capture_mapping
from .snapshot import same

FORMAT = 'vn_unity_container:root-letter-staffroll'
PACKAGE = 'vn_unity_container:root-letter-staffroll-assets'
CONFIG = {'variant': 'root-letter-en-staffroll-crlf-v1'}
NAME = b't_staffroll'
NAME_PREFIX = Struct('<I').pack(len(NAME)) + NAME + b'\0'
U32 = Struct('<I')
DECLARATION = re.compile(r'#ScaleX\[0\.[0-9]+\]')
MAX_BYTES = 64 * 1024
MAX_ROWS = 1024


def fail(detail):
    raise FormatError('variant', detail)


def validate_config(config):
    if not isinstance(config, Mapping) or dict(config) != CONFIG:
        fail('Select the Root Letter English staff-roll format')


@dataclass(frozen=True, slots=True)
class Line:
    prefix: str
    content: str


def read_staffroll(raw):
    header = len(NAME_PREFIX) + U32.size
    if type(raw) is not bytes or not header < len(raw) <= MAX_BYTES or not raw.startswith(NAME_PREFIX):
        fail('Expected the Root Letter staff-roll TextAsset')
    size, = U32.unpack_from(raw, len(NAME_PREFIX))
    end = header + size
    tail = bytes((-size) % 4 + 4)
    if end + len(tail) != len(raw) or raw[end:] != tail:
        fail('Invalid Root Letter TextAsset body and empty native path')
    try:
        body = raw[header:end].decode('utf-8', 'strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid UTF-8 in staff-roll body') from error
    if not body.endswith('\r\n') or body.startswith('\ufeff'):
        fail('Preserve the staff-roll CRLF records')
    rows = body.split('\r\n')
    if len(rows) > MAX_ROWS:
        fail('Staff-roll row count exceeds its budget')
    lines = []
    for raw_line in rows:
        match = DECLARATION.match(raw_line)
        prefix = match.group(0) if match else ''
        content = raw_line[len(prefix):]
        if content and not valid_content(content, allow_empty=True):
            fail('Unknown character or render directive in staff-roll row')
        lines.append(Line(prefix, content))
    return tuple(lines)


def valid_content(text, *, allow_empty=False):
    return (type(text) is str and (literal(text) or (allow_empty and all(c in (' ', '\u3000') for c in text)))
            and not any(c in text for c in '#\r\n\\<>[]\ufeff'))


class RootLetterStaffRoll:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    validate_config = staticmethod(validate_config)

    def parse(self, raw, config):
        self.validate_config(config)
        lines = read_staffroll(raw)
        units = tuple(Unit(f'line-{i + 1}', line.content, order=i) for i, line in enumerate(lines) if line.content.strip())
        return Document(self.format_id, raw, units, lines)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('Expected a staff-roll document and translation mapping')
        original = self.parse(document.raw, config)
        try:
            edits = capture_mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Cannot capture staff-roll edits') from error
        if not same(original, document):
            fail('Staff-roll snapshot changed before rendering')
        by_key = {unit.key: unit for unit in original.units}
        if edits.keys() - by_key.keys() or any(not valid_content(value) for value in edits.values()):
            fail('Only known staff-roll rows with plain display text are editable')
        if all(before.source == edits.get(key, before.source) for key, before in by_key.items()):
            return original.raw
        lines = list(original.state)
        for key, value in edits.items():
            at = by_key[key].order
            lines[at] = replace(lines[at], content=value)
        try:
            body = '\r\n'.join(line.prefix + line.content for line in lines).encode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Invalid UTF-8 target in staff-roll row') from error
        output = NAME_PREFIX + U32.pack(len(body)) + body + bytes((-len(body)) % 4 + 4)
        if read_staffroll(output) != tuple(lines):
            fail('Staff-roll edit changed the native row structure')
        return output


class RootLetterDisplayText:
    def handler(self, raw):
        if raw.startswith(NAME_PREFIX):
            return RootLetterStaffRoll(), CONFIG
        return RootLetterDialogue(), {'variant': BINL}

    def parse(self, raw, _config):
        codec, config = self.handler(raw)
        return codec.parse(raw, config)

    def render(self, document, edits, _config):
        codec, config = self.handler(document.raw)
        return codec.render(document, edits, config)


class RootLetterStaffRollAssets(RootLetterAssets):
    codec_id = PACKAGE
    dialogue_format = RootLetterDisplayText

    def dialogue_name(self, assets, start, size):
        if (len(NAME_PREFIX) <= size <= MAX_BYTES
                and self.archive.read(assets, start, len(NAME_PREFIX)) == NAME_PREFIX):
            read_staffroll(self.archive.read(assets, start, size))
            return NAME.decode('ascii')
        return super().dialogue_name(assets, start, size)

    def snapshot(self, sources, config, context):
        index, native, bindings = super().snapshot(sources, config, context)
        members = tuple(replace(member, name='display/staffroll--11743.staffroll')
                        if member.name == 'dialogue/t_staffroll--11743.binl' else member
                        for member in index.members)
        return replace(index, members=members), native, bindings
