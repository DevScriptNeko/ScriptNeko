# SPDX-License-Identifier: GPL-3.0-only
"""Exact English nameplate and backlog captions, independent of native speaker identity."""

from collections.abc import Mapping
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit
from .seven_days_window_ui import decode, encoding


MEMBER = 'gsys/macro.ks'
ID = 'vn_kirikiri:seven-days-en-speaker-captions'
CONFIG = {'variant':'speaker-captions'}
STRUCTURE = '079794aad7a45c8b949535cbdddda79e6d49dc1fba8220e327d7bd68a343d0b0'
SELECTOR = re.compile(r"""mp\.n == '([^'\\\r\n]+)'""")
VALUE = re.compile(r"""(?<=mp\.eng = ')(?:\\'|[^'\\\r\n])+(?='")""")
ROWS = tuple(row for row in range(329,542,2) if row!=521)


def valid_caption(value):
    return (type(value) is str and 1<=len(value)<=128 and value.strip()==value
            and all(char not in '"\\[]' and unicodedata.category(char)[0]!='C'
                    and char not in '\u2028\u2029' for char in value))


def inspect_captions(raw):
    lines = decode(raw)
    if len(lines)<546:
        raise FormatError('speaker_captions','Seven Days nameplate macro is incomplete')
    masked = list(lines)
    fields = {}
    native_keys = set()
    for row in ROWS:
        selectors = tuple(SELECTOR.finditer(lines[row-2]))
        values = tuple(VALUE.finditer(lines[row-1]))
        if len(selectors)!=1 or len(values)!=1 or selectors[0][1] in native_keys:
            raise FormatError('speaker_captions','Seven Days nameplate branch is not the verified literal route')
        native = selectors[0][1]
        native_keys.add(native)
        source = values[0][0].replace("\\'","'")
        if not valid_caption(source):
            raise FormatError('speaker_captions','Seven Days nameplate captions require bounded literal text')
        start,end = values[0].span()
        original = lines[row-1]
        masked[row-1] = original[:start]+original[end:]
        fields[f'speaker-caption-{row}'] = (row-1,start,end,native,source)
    if sha256(encoding(masked)).hexdigest()!=STRUCTURE:
        raise FormatError('speaker_captions','Seven Days macro contains changes outside approved English captions')
    return lines,fields


class SevenDaysSpeakerCaptions:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact Seven Days nameplate projection')

    def parse(self,raw,config):
        self.validate_config(config)
        _,fields = inspect_captions(raw)
        return Document(ID,raw,tuple(Unit(key,field[4],speaker=field[3],order=order)
                                     for order,(key,field) in enumerate(fields.items())),None)

    def render(self,document,translations,config):
        if (type(document) is not Document or document.state is not None
                or self.parse(document.raw,config)!=document or not isinstance(translations,Mapping)):
            raise FormatError('snapshot','Use a verified Seven Days nameplate snapshot')
        lines,fields = inspect_captions(document.raw)
        if translations.keys()-fields.keys() or not all(valid_caption(text) for text in translations.values()):
            raise FormatError('speaker_captions','Unknown nameplate or invalid native caption')
        for key,value in translations.items():
            row,first,last,_,stock = fields[key]
            if value!=stock:
                lines[row] = lines[row][:first]+value.replace("'","\\'")+lines[row][last:]
        result = encoding(lines)
        reread = self.parse(result,config)
        expected = [(unit.key,translations.get(unit.key,unit.source),unit.speaker) for unit in document.units]
        if [(unit.key,unit.source,unit.speaker) for unit in reread.units]!=expected:
            raise FormatError('speaker_captions','Native nameplate edit changed its source identity')
        return result
