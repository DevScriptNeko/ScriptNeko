# SPDX-License-Identifier: GPL-3.0-only
"""Exact English display fields of the Seven Days configuration script."""

from collections.abc import Mapping
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit


ID = 'vn_kirikiri:seven-days-en-config-ui'
CONFIG = {'variant': 'seven-days-en-config-ui-v1'}
MEMBER = 'gsys/SystemConfig.tjs'
STRUCTURE = '9dbf42e690fe984d7cabeb31e50958de238958d6fc0363d414dd7e4cae917a6a'
MAX_BYTES = 128 * 1024
MAX_TEXT = 256
ROWS = {
    116: ('resetEng', ()),
    118: ('titleEng', ()),
    120: ('exitEng', ()),
    122: ('backEng', ()),
    125: ('saveEng', ()),
    127: ('loadEng', ()),
    132: ('storyEng', ()),
    136: ('volEng', ('[name]',)),
    139: ('sampleEng', ('[name]',)),
    142: ('voicecutEng', ()),
    150: ('textspeedEng', ()),
    152: ('autospeedEng', ()),
    156: ('skipEng', ()),
    162: ('selskipEng', ()),
    164: ('selautoEng', ()),
    166: ('fontEng', ()),
    168: ('fontdefEng', ()),
    174: ('winopaEng', ()),
    178: ('edgeEng', ()),
    184: ('selcolorEng', ()),
    186: ('fbfLanguageIsEnglishEng', ()),
    190: ('fullEng', ()),
    194: ('winsizeEng', ('[name]',)),
    201: ('effectEng', ()),
    235: ('dialogconEng', ('[name]',)),
    243: ('cvvolEng', ('[name]',)),
    247: ('cvmuteEng', ('[name]',)),
    251: ('cvtestEng', ('[name]',)),
    255: ('cvallonEng', ()),
    257: ('cvalloffEng', ()),
    261: ('soundEng', ()),
    263: ('displayEng', ()),
    265: ('textEng', ()),
    269: ('charaEng', ()),
    425: ('testTextStrEng', ('@',)),
}
ASSIGNMENT = re.compile(r'^[ \t]*testTextStrEng[ \t]*=[ \t]*"(?P<body>[^"\\\r\n]+)"[ \t]*;[ \t]*(?:\r?\n)?$')
ENTRY = re.compile(r'^[ \t]*"(?P<key>[A-Za-z][A-Za-z0-9]+)"[ \t]*=>[ \t]*"(?P<body>[^"\\\r\n]+)"[ \t]*,?[ \t]*(?:\r?\n)?$')
CONTROLS = re.compile(r'\[name\]|[@\[\]]')


def valid_value(text, controls):
    return (type(text) is str and 1 <= len(text) <= MAX_TEXT
            and all(part.strip() == part and part for part in text.split('@'))
            and all(char not in '\\"' and unicodedata.category(char)[0] != 'C'
                    and char not in '\u2028\u2029' for char in text)
            and tuple(CONTROLS.findall(text)) == controls)


def decode(raw):
    if type(raw) is not bytes or len(raw) > MAX_BYTES or not raw.startswith(b'\xff\xfe'):
        raise FormatError('config_ui', 'Expected a bounded UTF-16LE Seven Days configuration script')
    try:
        return raw[2:].decode('utf-16-le').splitlines(keepends=True)
    except UnicodeError as error:
        raise FormatError('config_ui', 'Invalid Seven Days configuration encoding') from error


def inspect_rows(lines):
    fields = {}
    for number, (key, controls) in ROWS.items():
        if number > len(lines):
            raise FormatError('config_ui', 'Seven Days configuration is missing an expected display field', key)
        row = lines[number-1]
        pattern = ASSIGNMENT if key == 'testTextStrEng' else ENTRY
        match = pattern.fullmatch(row)
        if not match or (pattern is ENTRY and match['key'] != key) or not valid_value(match['body'], controls):
            raise FormatError('config_ui', 'Seven Days configuration display field changed shape', key)
        start, end = match.span('body')
        fields[key] = (number-1, start, end, match['body'])
    return fields


def encoding(lines):
    return b'\xff\xfe'+''.join(lines).encode('utf-16-le')


def structure_sha(lines, fields):
    masked = list(lines)
    for number,start,end,_ in fields.values():
        masked[number] = masked[number][:start]+masked[number][end:]
    return sha256(encoding(masked)).hexdigest()


class SevenDaysConfigUi:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Seven Days English configuration display fields')

    def parse(self, raw, config):
        self.validate_config(config)
        lines = decode(raw)
        fields = inspect_rows(lines)
        if structure_sha(lines,fields) != STRUCTURE:
            raise FormatError('config_ui', 'Seven Days configuration contains changes outside the selected display fields')
        return Document(self.format_id,raw,tuple(Unit(key,entry[3],order=index)
                                                 for index,(key,entry) in enumerate(fields.items())),None)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot', 'Use an inspected Seven Days configuration document')
        checked = self.parse(document.raw, config)
        if document != checked or document.state is not None:
            raise FormatError('snapshot', 'Seven Days configuration document is stale')
        changes = dict(translations)
        lines = decode(checked.raw)
        fields = inspect_rows(lines)
        if changes.keys() - fields.keys():
            raise FormatError('config_ui', 'Unknown Seven Days configuration display field')
        for key,value in changes.items():
            number,start,end,_ = fields[key]
            if not valid_value(value,ROWS[number+1][1]):
                raise FormatError('config_ui', 'Preserve the display controls and avoid native script delimiters',key)
            lines[number] = lines[number][:start]+value+lines[number][end:]
        output = encoding(lines)
        self.parse(output,config)
        return output
