# SPDX-License-Identifier: GPL-3.0-only
"""Bounded DR2 Common WAD global-string table with an immutable section roster.

The older DR1 table layout is described by the author of
github.com/morgana-x/dr_localization_bin_tool at 1dcf4f13b41c15f5c82f389006481b9a31c0d0f0.
This independent parser verifies its own DR2 extent, offsets, keys and locales.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit


ID = 'vn_agar:dr2-localization-common-literals'
VARIANT = 'dr2-common-global-languages-exact-v1'
ROSTER = ((0,'String IDs',0),(1,'English',2),(2,'Japanese',12),(3,'Chinese',14))
COUNT = 157
MAX_SIZE = 512*1024
MAX_TEXT = 2048
CONTROL = frozenset('<>{}[]@$%\\')


@dataclass(frozen=True)
class Section:
    header: bytes
    complete: bytes
    values: tuple


def sections(raw):
    if type(raw) is not bytes or not 4<=len(raw)<=MAX_SIZE or unpack_from('<I',raw)[0]!=len(ROSTER):
        raise FormatError('layout','Expected the bounded DR2 Common localization table')
    results = []
    cursor = 4
    for identity,locale,language_code in ROSTER:
        header = pack('<2I',identity,len(locale))+locale.encode('ascii')+pack('<2I',language_code,COUNT)
        start = cursor
        if raw[start:start+len(header)]!=header:
            raise FormatError('layout','Localization section identity or locale differs from stock')
        cursor += len(header)
        if cursor+4*(COUNT+1)>len(raw):
            raise FormatError('layout','Localization offset directory is truncated')
        slots = unpack_from(f'<{COUNT+1}I',raw,cursor)
        cursor += 4*len(slots)
        if slots[0] or slots[-1]>len(raw)-cursor or any(a>=b or b-a>MAX_TEXT for a,b in zip(slots,slots[1:])):
            raise FormatError('layout','Localization string offsets are outside exact bounds')
        strings = []
        for begin,end in zip(slots,slots[1:]):
            entry = raw[cursor+begin:cursor+end]
            if not entry.endswith(b'\0') or b'\0' in entry[:-1]:
                raise FormatError('layout','Localization entry has an unexpected NUL boundary')
            try:
                strings.append(entry[:-1].decode('utf-8',errors='strict'))
            except UnicodeDecodeError as error:
                raise FormatError('encoding','Native localization entry is not UTF-8') from error
        cursor += slots[-1]
        results.append(Section(header,raw[start:cursor],tuple(strings)))
    if cursor!=len(raw):
        raise FormatError('layout','Unexpected bytes after the DR2 localization table')
    return tuple(results)


def guarded_digest(groups, editable):
    digest = sha256()
    for index,group in enumerate(groups):
        if index!=1:
            digest.update(group.complete)
            continue
        digest.update(group.header)
        for order,text in enumerate(group.values):
            if order not in editable:
                digest.update(pack('<I',order))
                digest.update(text.encode('utf-8')+b'\0')
    return digest.hexdigest()


def literal(text):
    return type(text) is str and bool(text.strip()) and all(char.isprintable() and char not in CONTROL for char in text)


def build_english(header, values):
    cursor = 0
    slots = [cursor]
    contents = []
    for value in values:
        try:
            encoded = value.encode('utf-8',errors='strict')+b'\0'
        except UnicodeEncodeError as error:
            raise FormatError('encoding','Replacement cannot be saved as UTF-8') from error
        if len(encoded)>MAX_TEXT:
            raise FormatError('limit','Replacement exceeds the native localization entry limit')
        cursor += len(encoded)
        slots.append(cursor)
        contents.append(encoded)
    return header+pack(f'<{len(slots)}I',*slots)+b''.join(contents)


class Dr2Localization:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','editable_english_slots','guarded_sha256'}
                or config['variant']!=VARIANT):
            raise FormatError('config','Select an exact DR2 English localization section')
        slots,checksum = config['editable_english_slots'],config['guarded_sha256']
        if (type(slots) not in (list,tuple) or not 1<=len(slots)<=COUNT
                or any(type(slot) is not int or not 0<=slot<COUNT for slot in slots) or list(slots)!=sorted(set(slots))
                or type(checksum) is not str or not re.fullmatch(r'[a-f0-9]{64}',checksum)):
            raise FormatError('config','DR2 localization slot list or guarded checksum is invalid')

    def parse(self,raw,config):
        self.validate_config(config)
        groups = sections(raw)
        selected = config['editable_english_slots']
        if guarded_digest(groups,set(selected))!=config['guarded_sha256']:
            raise FormatError('lineage','A preserved DR2 localization row or section changed')
        identifiers = groups[0].values
        units = []
        for slot in selected:
            original = groups[1].values[slot]
            if not literal(original) or identifiers.count(identifiers[slot])!=1:
                raise FormatError('controls','Expected a qualified visible literal and an unambiguous localization identifier')
            units.append(Unit(f'en-{slot:04d}',original,order=len(units)))
        return Document(self.format_id,raw,tuple(units),groups)

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('contract','DR2 localization rebuild requires valid native text and replacements')
        canonical = self.parse(document.raw,config)
        if document!=canonical or document.state!=canonical.state:
            raise FormatError('snapshot','DR2 localization document no longer matches its native table')
        if set(translations)-{unit.key for unit in canonical.units}:
            raise FormatError('unknown_key','Replacement targets an unqualified localization row')
        if not translations:
            return canonical.raw
        ids,english,japanese,chinese = canonical.state
        values = list(english.values)
        for slot,unit in zip(config['editable_english_slots'],canonical.units,strict=True):
            target = translations.get(unit.key,unit.source)
            if not literal(target):
                raise FormatError('controls','Only literal English localization rows may be replaced')
            values[slot] = target
        result = pack('<I',len(ROSTER))+ids.complete+build_english(english.header,values)+japanese.complete+chinese.complete
        checked = self.parse(result,config)
        if tuple(unit.source for unit in checked.units)!=tuple(translations.get(unit.key,unit.source) for unit in canonical.units):
            raise FormatError('verify','Rebuilt localization literals differ on fresh native read')
        return result
