# SPDX-License-Identifier: GPL-3.0-only
"""Append-only visible text edits for the exact English Rose2 mission displays."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, Unit

from .native import HEADER, MAX_BYTES, MAX_TABLE, U32, Reader, argument, encoded_string, fail, language_groups, parse_native
from .rose2_mission_slots import MISSION_OPERANDS
from .rose2_shared_text import Slot, validate


ID = 'vn_nscript_nsp:rose2-mission-text'
STOCK = '5d4711354d814578345638601e7410f6af342d74699f72327930213e40241527'
STOCK_COUNT = 961
STOCK_BRANCH = 'en'
CONFIG = {'member':'_mission','locale':STOCK_BRANCH}
MEMBER_PATH = 'RGD/script/compiled/_mission.nsp'
REGISTER = re.compile(r'mission_(?:[1-9]|1[0-3])\Z')
PLAIN = re.compile(r"`([^`\\]+)(`'?)\Z")
STYLED = re.compile(r'(%w530\^<size=200><line-height=(?:200|230)>)(.+)\Z')
SPACING = re.compile(r'(\s*)(.*?)(\s*)\Z')
VISIBLE = Slot('mission-span',0,0,0,'mission-plain')


def validate_span(value):
    visible = validate(VISIBLE,value)
    if '^' in visible:
        fail('literal','Mission translations cannot introduce a native caret token')
    return visible


@dataclass(frozen=True, slots=True)
class Field:
    offset: int
    plain: bool
    prefix: str
    suffix: str
    spaces: tuple[tuple[str,str], ...]
    source: tuple[str, ...]
    current: tuple[str, ...]

    def key(self, index):
        return f'mission-{self.offset:07d}-{index+1}'

    def wrap(self, pieces):
        if len(pieces)!=len(self.spaces):
            fail('literal','Rose2 mission changed the number of visible segments')
        spans = []
        for target,(left,right) in zip(pieces,self.spaces,strict=True):
            plain = validate_span(target)
            if plain!=plain.strip():
                fail('literal','Mission translations must preserve the original surrounding spaces')
            spans.append(left+plain+right)
        return self.prefix+'\\'.join(spans)+self.suffix


def field(offset, original, edited):
    plain = PLAIN.fullmatch(original)
    style = STYLED.fullmatch(original)
    if plain:
        prefix = '`'
        body,suffix = plain.groups()
    elif style:
        prefix,body = style.groups()
        suffix = ''
    else:
        fail('literal','Unknown Rose2 mission formatting envelope')
    parts = [SPACING.fullmatch(line) for line in body.split('\\')]
    if any(match is None for match in parts):
        fail('literal','Unexpected whitespace in a Rose2 mission field')
    spaces = tuple((match[1],match[3]) for match in parts)
    source = tuple(validate_span(match[2]) for match in parts)
    if not edited.startswith(prefix) or (suffix and not edited.endswith(suffix)):
        fail('literal','Rose2 mission text lost its original control tokens')
    tail = len(edited)-len(suffix)
    segments = edited[len(prefix):tail].split('\\')
    current = tuple(segment.strip() for segment in segments)
    found = Field(offset,bool(plain),prefix,suffix,spaces,source,current)
    if found.wrap(current)!=edited:
        fail('literal','Rose2 mission text changed controls or surrounding spaces')
    return found


def register(native, child):
    if child.kind!=6:
        return None
    reader = Reader(native.code)
    reader.pos = child.offset
    leaf = argument(reader,native.strings)
    if leaf.kind==0 and REGISTER.fullmatch(native.strings[leaf.value]):
        return native.strings[leaf.value]
    return None


def assemble(stock, end, updated):
    table, code = {}, bytearray(stock[:end])
    for offset,value in updated.items():
        if value not in table:
            table[value] = (STOCK_COUNT+len(table),encoded_string(value))
        U32.pack_into(code,HEADER.size+offset,table[value][0])
    if STOCK_COUNT+len(table)>MAX_TABLE:
        fail('limit','Rose2 mission text table exceeds its native limit')
    U32.pack_into(code,12,STOCK_COUNT+len(table))
    result = b''.join((code,*(payload for _,payload in table.values()),stock[end:]))
    if len(result)>MAX_BYTES:
        fail('limit','Rose2 mission file exceeds its native limit')
    return result


def inspect(raw):
    native = parse_native(raw)
    if not STOCK_COUNT<=len(native.strings)<=STOCK_COUNT+len(MISSION_OPERANDS):
        fail('integrity','Unexpected Rose2 mission string table length')
    strings = Reader(raw)
    strings.pos = HEADER.size+len(native.code)
    for _ in range(STOCK_COUNT):
        strings.string()
    original = bytearray(raw[:strings.pos])
    U32.pack_into(original,12,STOCK_COUNT)
    en = {row.offset:row for _,rows in language_groups(native,STOCK_BRANCH) for row in rows}
    visible, edited = [], {}
    for instruction,offset,stock_index in MISSION_OPERANDS:
        row = en.get(instruction)
        if row is None or (row.op,row.action,len(row.arguments))!=(0,'mov',2):
            fail('integrity','Rose2 mission field moved outside an English string assignment')
        dest,ref = row.arguments
        if register(native,dest) is None or ref.kind!=3 or ref.offset!=offset or (ref.value<STOCK_COUNT and ref.value!=stock_index):
            fail('integrity','Rose2 mission assignment changes an unqualified native operand')
        U32.pack_into(original,HEADER.size+offset,stock_index)
        value = field(offset,native.strings[stock_index],native.strings[ref.value])
        visible.append(value)
        if value.source!=value.current:
            edited[offset] = value.wrap(value.current)
    stock = bytes(original)+raw[native.string_end:]
    if sha256(stock).hexdigest()!=STOCK:
        fail('integrity','Expected exact Rose2 mission stock outside English visible operands')
    if assemble(stock,strings.pos,edited)!=raw:
        fail('integrity','Rose2 mission text is not a canonical append-only edit')
    return stock,strings.pos,tuple(visible)


class Rose2MissionText:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail('config','Select the exact English Rose2 mission carrier')

    def parse(self, raw, config):
        self.validate_config(config)
        _,_,fields = inspect(raw)
        segments = ((item.key(index),value) for item in fields for index,value in enumerate(item.current))
        return Document(ID,raw,tuple(Unit(key,value,order=order) for order,(key,value) in enumerate(segments)),())

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations,Mapping) or self.parse(document.raw,config)!=document:
            fail('snapshot','Expected the exact inspected Rose2 mission text projection')
        if set(translations) - {unit.key for unit in document.units}:
            fail('literal','Unexpected Rose2 mission translation key')
        stock,end,fields = inspect(document.raw)
        edited,expected = {}, {}
        for item in fields:
            current = tuple(translations.get(item.key(index),value) for index,value in enumerate(item.current))
            expected.update((item.key(index),value) for index,value in enumerate(current))
            if current!=item.source:
                edited[item.offset]=item.wrap(current)
        result = assemble(stock,end,edited)
        if {unit.key:unit.source for unit in self.parse(result,config).units}!=expected:
            fail('projection','Rose2 mission native rendering changed its expected projection')
        return result
