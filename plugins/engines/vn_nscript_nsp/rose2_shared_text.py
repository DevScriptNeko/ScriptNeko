# SPDX-License-Identifier: GPL-3.0-only
"""Append-only literal edits for three exact Rose Guns Days Season 2 NSP carriers."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, Unit

from .native import HEADER, MAX_TABLE, U32, Reader, encoded_string, fail, literal, parse_native

ID = 'vn_nscript_nsp:rose2-shared-text'
BATTLE_TOKEN = '%dif_level'
BATTLE_PATTERN = re.compile(r'%dif_level(?![a-zA-Z0-9_])')


@dataclass(frozen=True, slots=True)
class Slot:
    key: str
    instruction: int
    offset: int
    index: int
    kind: str
    wrapper: tuple[str,str] = ('','')


def choice(instruction, offset, index, wrapped=True):
    return Slot(f'choice-{offset:07d}',instruction,offset,index,'choice',('`','`') if wrapped else ('',''))


TITLE_CHOICES = (
    choice(5064,5069,94), choice(5064,5079,96),
    choice(9007,9012,138), choice(9007,9022,140),
    choice(9049,9054,142), choice(9049,9064,143),
    choice(9091,9096,144), choice(9091,9106,145),
    choice(9133,9138,146), choice(9133,9148,147),
    choice(9675,9680,153,False), choice(9675,9690,155,False),
    choice(9707,9712,157), choice(9707,9722,158),
    choice(10042,10047,161), choice(10042,10057,163),
    choice(10377,10382,166), choice(10377,10392,168),
)


@dataclass(frozen=True, slots=True)
class Member:
    stem: str
    count: int
    sha256: str
    slots: tuple[Slot,...]

    @property
    def path(self):
        return f'RGD/script/compiled/{self.stem}.nsp'


MEMBERS = {
    'combat': Member('_battlevisual',853,'3155d957d226908c4e52a41ec51966c868a09edb9330842d67d265374ec2b809',(
        Slot('combat-0018461',18458,18461,203,'combat'),
        Slot('combat-0018534',18531,18534,204,'combat'),
    )),
    'title': Member('title',302,'dd30612757f059e2c79b3a1fb59bb74bbfd2b669842b8888a50c7085a6741901',
        tuple(sorted((*TITLE_CHOICES,
            Slot('intro-0005041',5038,5041,93,'shared-print'),
            Slot('text-0008886',8883,8886,131,'en-print'),
            Slot('intro-0009618',9615,9618,152,'shared-print',('*','')),
        ),key=lambda item:item.offset))),
    'window-caption': Member('script',15,'8464cd43f743d0c237234bd839e48977ea1a0074d9f489df8af8aa2b7fbdce55',(
        Slot('caption-0000021',16,21,0,'caption'),
    )),
}


def visible(slot, value):
    prefix,suffix = slot.wrapper
    if not value.startswith(prefix) or not value.endswith(suffix) or len(value) < len(prefix)+len(suffix):
        fail('literal','Rose2 native text lost its structural wrapper')
    body = value[len(prefix):len(value)-len(suffix)]
    return validate(slot,body)


def validate(slot, body):
    if not literal(body):
        fail('literal','Expected a visible Rose2 literal')
    if slot.kind=='en-print':
        # Keep the existing English title unit's established literal rules.
        return body
    plain = BATTLE_PATTERN.sub('',body) if slot.kind=='combat' else body
    if slot.kind=='combat' and len(BATTLE_PATTERN.findall(body))!=1:
        fail('literal','Combat text requires the original difficulty placeholder exactly once')
    if not literal(plain) or any(char in plain for char in '`%$@<>\\') or plain.lstrip().startswith('*'):
        fail('literal','Rose2 text may not add a native control token')
    return body


def assemble(base, string_end, member, targets):
    added, code = {}, bytearray(base[:string_end])
    for slot in member.slots:
        if slot.key not in targets:
            continue
        value = validate(slot,targets[slot.key])
        prefix,suffix = slot.wrapper
        new = prefix+value+suffix
        if new not in added:
            added[new] = (member.count+len(added),encoded_string(new))
        U32.pack_into(code,HEADER.size+slot.offset,added[new][0])
    if member.count+len(added)>MAX_TABLE:
        fail('limit','Rose2 literal table exceeds its native limit')
    U32.pack_into(code,12,member.count+len(added))
    return b''.join((code,*(payload for _,payload in added.values()),base[string_end:]))


def inspect(raw, member):
    native = parse_native(raw)
    if not member.count <= len(native.strings) <= member.count+len(member.slots):
        fail('integrity','Unexpected Rose2 stock string table length')
    reader = Reader(raw)
    reader.pos = HEADER.size+len(native.code)
    for _ in range(member.count):
        reader.string()
    stock_end = reader.pos
    original = bytearray(raw[:stock_end])
    U32.pack_into(original,12,member.count)
    instructions = {item.offset:item for item in native.instructions}
    source,changed = {},{}
    for slot in member.slots:
        row = instructions.get(slot.instruction)
        if row is None:
            fail('integrity','Missing exact Rose2 instruction')
        expected = (0,'select') if slot.kind=='choice' else (0,'caption') if slot.kind=='caption' else (1,1)
        candidates = row.arguments[::2] if slot.kind=='choice' else row.arguments
        ref = next((arg for arg in candidates if arg.kind==3 and arg.offset==slot.offset),None)
        if (row.op,row.action)!=expected or ref is None or ref.value<member.count and ref.value!=slot.index:
            fail('integrity','Rose2 literal moved outside its exact native operand')
        U32.pack_into(original,HEADER.size+slot.offset,slot.index)
        before = visible(slot,native.strings[slot.index])
        current = visible(slot,native.strings[ref.value])
        source[slot.key] = (before,current)
        if before!=current:
            changed[slot.key] = current
    base = bytes(original)+raw[native.string_end:]
    if sha256(base).hexdigest()!=member.sha256:
        fail('integrity','Expected exact Rose2 stock carrier outside admitted literal offsets')
    if changed or len(native.strings)!=member.count:
        if assemble(base,stock_end,member,changed)!=raw:
            fail('integrity','Rose2 translation is not a canonical append-only edit')
    return base,stock_end,source


class Rose2SharedText:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if (not isinstance(config,Mapping) or set(config)!={'member'}
                or not isinstance(config['member'],str) or config['member'] not in MEMBERS):
            fail('config','Select one exact Rose2 compiled text carrier')

    def parse(self,raw,config):
        self.validate_config(config)
        _,_,source = inspect(raw,MEMBERS[config['member']])
        return Document(ID,raw,tuple(Unit(key,value,order=index)
                    for index,(key,(_,value)) in enumerate(source.items())),())

    def render(self,document,translations,config):
        if (type(document) is not Document or not isinstance(translations,Mapping)
                or self.parse(document.raw,config)!=document):
            fail('snapshot','Expected its exact inspected Rose2 text projection')
        member = MEMBERS[config['member']]
        base,string_end,source = inspect(document.raw,member)
        if set(translations)-source.keys():
            fail('literal','Unexpected Rose2 translation key')
        expected = {key:translations.get(key,current) for key,(_,current) in source.items()}
        changed = {key:value for key,value in expected.items() if value!=source[key][0]}
        result = assemble(base,string_end,member,changed)
        reread = self.parse(result,config)
        if {unit.key:unit.source for unit in reread.units}!=expected:
            fail('projection','Rose2 write changed its expected projection')
        return result
