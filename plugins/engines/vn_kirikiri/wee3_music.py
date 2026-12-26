# SPDX-License-Identifier: GPL-3.0-only
"""Optional original WEE3 music metadata, never a source of speaker names.

The shipped UTF-8 table maps a fixed playback filename to a track title.
The first column, ordering, comment and CRLF are part of the template.
The title is metadata. Its use as visible game text has not been verified.
"""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit


MEMBER = 'main/musiclist.csv'
CONFIG = {'variant': 'wee3-utf8-music-titles-v1'}
ARCHIVE = 'wee3-legacy-unprotected-pinned-iend-menu-music-v1'
LIMIT = 32 * 1024
_TEMPLATE = 'd58952da5302fb10e1cecada10990cbbdba5ad0ef4c4c6d45f493ed3c0ff2fdd'


def _title(value):
    # The reader splits an unquoted line at commas. Do not invent CSV escapes.
    if (type(value) is not str or not 1 <= len(value) <= 120 or value != value.strip()
            or not value.isprintable() or not any(c.isalnum() for c in value)
            or any(c in value for c in ',"\\()&%$@{}[]\x60;') or value[0] in '=+-'):
        raise FormatError('literal', 'Enter one plain track title without CSV delimiters or controls')


def parse(raw, format_id):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise FormatError('variant', 'Expected the reviewed WEE3 track list')
    try:
        text = raw.decode('utf-8')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid UTF-8 music list') from exc
    rows = text.split('\r\n')
    if len(rows) != 37 or rows[-1] or not rows[0].startswith('#') or '\0' in text:
        raise FormatError('structure', 'Expected a WEE3 header and 35 CRLF-terminated titles')
    fixed = [rows[0]]
    units = []
    for number, row in enumerate(rows[1:-1], 1):
        filename, _, title = row.partition(',')
        _title(title)
        fixed.append(filename + ',\0')
        units.append(Unit(f'music.title.{number:02d}', title, order=number - 1))
    template = '\r\n'.join([*fixed, '']).encode('utf-8')
    if sha256(template).hexdigest() != _TEMPLATE:
        raise FormatError('verification', 'WEE3 track filenames or layout changed')
    return Document(format_id, raw, tuple(units), tuple(fixed))


def render(document, translations, format_id):
    if type(document) is not Document or not isinstance(translations, Mapping):
        raise FormatError('contract', 'Expected a WEE3 track list and a text mapping')
    original = parse(document.raw, format_id)
    if document != original or document.state != original.state:
        raise FormatError('snapshot', 'The original WEE3 music list changed')
    edits = dict(translations)
    expected = {unit.key: unit.source for unit in original.units}
    if edits.keys() - expected.keys():
        raise FormatError('key', 'Unknown WEE3 track field')
    rows = [original.state[0]]
    for prefix, unit in zip(original.state[1:], original.units, strict=True):
        title = edits.get(unit.key, unit.source)
        _title(title)
        rows.append(prefix[:-1] + title)
    result = '\r\n'.join([*rows, '']).encode('utf-8')
    fresh = parse(result, format_id)
    if fresh.state != original.state or {u.key: u.source for u in fresh.units} != expected | edits:
        raise FormatError('verification', 'WEE3 track list changed on readback')
    return result
