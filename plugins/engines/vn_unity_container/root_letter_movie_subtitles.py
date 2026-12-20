"""Root Letter native movie captions, with immutable timing metadata.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import mapping as capture_mapping
from .snapshot import same

FORMAT = 'vn_unity_container:root-letter-movie-subtitle'
CONFIG = {'variant': 'root-letter-en-movie-subtitle-v1'}
MOVIE_PATH_IDS = {2999, 3811, 4420, 4463, 4582, 5072, 5474, 5546, 7874, 8294, 9351, 10428, 11884}
NAME = re.compile(rb'(?:OP_MOVIE_1|result_00[3-8]|RT_MV_scene_00[134567])')
ROW = re.compile(r'([ ]*([0-9]{1,9})[ ]*,[ ]*([0-9]{1,9})[ ]*,)(.*)')
U32 = Struct('<I')
MAX_BYTES = 128 * 1024
MAX_ROWS = 2048
RENDER_DIRECTIVES = ('POSX', 'POSY', 'SCALE', 'FADETIME', 'ALIGNLEFT', 'LINESPACE')


def fail(message):
    raise FormatError('variant', message)


@dataclass(frozen=True, slots=True)
class NativeRow:
    timing: str
    text: str


@dataclass(frozen=True, slots=True)
class NativeCaptions:
    name_header: bytes
    rows: tuple[NativeRow, ...]


def suitable_text(value, *, allow_blank=False):
    return (type(value) is str and (allow_blank or bool(value.strip()))
            and all(c == '\n' or not unicodedata.category(c).startswith('C') for c in value)
            and not any(c in value for c in '\\<>=') and all(flag not in value for flag in RENDER_DIRECTIVES))


def inspect_captions(raw):
    if type(raw) is not bytes or not 12 < len(raw) <= MAX_BYTES:
        fail('Expected the bounded Root Letter movie subtitle TextAsset')
    n, = U32.unpack_from(raw)
    name_end = 4 + n
    header_end = (name_end + 3) & ~3
    if header_end + 8 > len(raw) or not NAME.fullmatch(raw[4:name_end]) or any(raw[name_end:header_end]):
        fail('Unexpected native Root Letter subtitle object name')
    length, = U32.unpack_from(raw, header_end)
    end = header_end + 4 + length
    tail = bytes((-length) % 4 + 4)
    if end + len(tail) != len(raw) or raw[end:] != tail:
        fail('Unexpected native subtitle body framing')
    try:
        payload = raw[header_end + 4:end].decode('utf8', 'strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'Invalid UTF-8 subtitle payload') from error
    if not payload.endswith('\r\n'):
        fail('Preserve the native CRLF subtitle boundaries')
    rows = payload.split('\r\n')[:-1]
    if not 1 <= len(rows) <= MAX_ROWS:
        fail('Native subtitle count exceeded bounds')
    result = []
    for row in rows:
        match = ROW.fullmatch(row)
        if not match:
            fail('Expected a timed subtitle record without render directives')
        timing, start, finish, raw_text = match.groups()
        text = raw_text.replace('\\n', '\n')
        if int(finish) <= int(start) or not suitable_text(text, allow_blank=True):
            fail('Unsupported native subtitle envelope or display syntax')
        result.append(NativeRow(timing, text))
    return NativeCaptions(raw[:header_end], tuple(result))


def subtitle_name(raw):
    name_length, = U32.unpack_from(raw)
    return raw[4:4 + name_length].decode('ascii')


class RootLetterMovieSubtitle:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('Select the exact Root Letter English movie subtitle format')

    def parse(self, raw, config):
        self.validate_config(config)
        native = inspect_captions(raw)
        return Document(FORMAT, raw, tuple(Unit(f'cue-{i + 1}', row.text, order=i)
                       for i, row in enumerate(native.rows) if row.text.strip()), native)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('Expected a movie subtitle document and translation mapping')
        original = self.parse(document.raw, config)
        try:
            edits = capture_mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Cannot capture movie subtitle edits') from error
        if not same(original, document):
            fail('Native subtitle snapshot changed before rendering')
        fields = {unit.key: unit.order for unit in original.units}
        if edits.keys() - fields.keys() or any(not suitable_text(value) for value in edits.values()):
            fail('Only timed display text is editable')
        changes = {fields[key]: value for key, value in edits.items()
                   if value != original.state.rows[fields[key]].text}
        if not changes:
            return original.raw
        rows = tuple(NativeRow(row.timing, changes.get(i, row.text)) for i, row in enumerate(original.state.rows))
        try:
            encoded = ''.join(row.timing + row.text.replace('\n', '\\n') + '\r\n'
                              for row in rows).encode('utf8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Invalid UTF-8 subtitle target') from error
        output = original.state.name_header + U32.pack(len(encoded)) + encoded + bytes((-len(encoded)) % 4 + 4)
        if inspect_captions(output) != NativeCaptions(original.state.name_header, rows):
            fail('Native subtitle edit changed the stable cue projection')
        return output
