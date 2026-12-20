# SPDX-License-Identifier: GPL-3.0-only
"""Isolated AIN codec combining existing MSG1 and proven independent English STR0 values."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, unpack_from
import zlib

from scriptneko.sdk import Document, FormatError, Unit
from .ain6 import Ain6Messages, HEADER, LIMIT, literal, plain
from .ain_speakers import strings_at
from .evenicle_battle_actors_union import ACTOR_INDEX_PAIRS, AIN_CONFIG, require_names


ID='vn_alicesoft_system4:evenicle-english-msg1-and-visible-str0'
CONFIG={'variant':'evenicle-steam-joint-msg1-independent-str0-v1'}
POLICY_SHA='bb81190ffd0b29e8adc0a0f883cf26150c2418326efcacbbadaea4c0875a3d4e'
POLICY=Path(__file__).with_name('joint_ain_scope.json').read_bytes().replace(b'\r\n',b'\n')
if sha256(POLICY).hexdigest()!=POLICY_SHA:
    raise RuntimeError('The proven Evenicle dictionary scope changed')
DECLARATION=json.loads(POLICY)
ADMITTED=tuple(DECLARATION['dictionary_indices'])
ADMITTED_SET=frozenset(ADMITTED)
MAX_VALUE_BYTES=1024
STRING_PREFIX='str-'


@dataclass(frozen=True)
class Snapshot:
    digest: bytes


@dataclass(frozen=True)
class Layout:
    body: bytes
    tail: bytes
    tail_at: int
    table_first: int
    table_end: int
    strings: tuple[bytes,...]


def string_table(values):
    return b'STR0'+pack('<I',len(values))+b'\0'.join(values)+b'\0'


def visible_value(raw):
    try:
        text=raw.decode('cp932','strict')
    except UnicodeError as error:
        raise FormatError('encoding','The Evenicle dictionary value is not valid CP932') from error
    if not literal(text) or len(raw)>MAX_VALUE_BYTES or text.encode('cp932','strict')!=raw:
        raise FormatError('literal','Expected the bounded plain Evenicle dictionary value')
    return text


def locate(raw):
    body=plain(raw)
    offset=AIN_CONFIG['message_offset']
    prefix=body[:offset+12]
    if len(prefix)!=offset+12 or sha256(prefix).hexdigest()!=DECLARATION['native_prefix_sha256']:
        raise FormatError('snapshot','The Evenicle original AIN message header differs')
    count,=unpack_from('<I',prefix,offset+4)
    if count!=DECLARATION['native_message_slots']:
        raise FormatError('snapshot','The Evenicle native message count differs')
    cursor=offset+12
    for _ in range(count):
        if cursor+4>len(body):
            raise FormatError('layout','Truncated Evenicle message record')
        width,=unpack_from('<I',body,cursor)
        cursor+=width+4
    tail=body[cursor:]
    first=AIN_CONFIG['string_offset']
    strings=tuple(strings_at(tail,first))
    end=first+len(string_table(strings))
    if (len(strings)!=DECLARATION['native_str0_slots'] or not tail.startswith(b'MAIN')
            or tail[end:end+4]!=b'FNAM'):
        raise FormatError('layout','Unexpected Evenicle dictionary extent')
    protected=string_table(tuple(b'' if i in ADMITTED_SET else value for i,value in enumerate(strings)))
    if sha256(tail[:first]+protected+tail[end:]).hexdigest()!=DECLARATION['protected_tail_with_admitted_values_masked_sha256']:
        raise FormatError('snapshot','Protected Evenicle source fields differ')
    return Layout(body,tail,cursor,first,end,strings)


def read_names(raw):
    strings=locate(raw).strings
    try:
        names={strings[key].decode('cp932'):strings[value].decode('ascii') for key,value in ACTOR_INDEX_PAIRS}
    except UnicodeError as error:
        raise FormatError('encoding','Protected Evenicle speaker labels are invalid') from error
    require_names(names)
    return names


def message_config(native):
    return AIN_CONFIG|{'tail_sha256':sha256(native.tail).hexdigest()}


def build(raw,values):
    native=locate(raw)
    payload=(native.body[:native.tail_at]+native.tail[:native.table_first]
        +string_table(values)+native.tail[native.table_end:])
    if len(payload)>LIMIT:
        raise FormatError('limit','Expanded Evenicle joint AIN exceeds its bound')
    compressed=zlib.compress(payload,9)
    return HEADER.pack(b'AI2\0\0\0\0\0',len(payload),len(compressed))+compressed


class EvenicleJointAin:
    api_version=1
    format_id=ID
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the proven joint Evenicle variant')

    def collection(self,raw,config):
        self.validate_config(config)
        native=locate(raw)
        cfg=message_config(native)
        messages=Ain6Messages().parse(raw,cfg)
        first=len(messages.units)
        dictionary=tuple(Unit(f'{STRING_PREFIX}{index:06d}',visible_value(native.strings[index]),order=order)
            for order,index in enumerate(ADMITTED,first))
        combined=Document(self.format_id,raw,(*messages.units,*dictionary),Snapshot(sha256(raw).digest()))
        return combined,native,messages,cfg

    def parse(self,raw,config):
        return self.collection(raw,config)[0]

    def render(self,document,replacements,config):
        if type(document) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('snapshot','Expected the original Evenicle joint document')
        baseline,native,messages,cfg=self.collection(document.raw,config)
        if baseline!=document or baseline.state!=document.state:
            raise FormatError('snapshot','The original Evenicle joint snapshot differs')
        names={widget.key:widget.source for widget in baseline.units}
        if any(key not in names or not literal(text) for key,text in replacements.items()):
            raise FormatError('literal','Evenicle replacements must name an authored existing literal field')
        changed={key:text for key,text in replacements.items() if text!=names[key]}
        if not changed:
            return document.raw
        message_edits={key:text for key,text in changed.items() if not key.startswith(STRING_PREFIX)}
        dictionary={int(key[len(STRING_PREFIX):]):text for key,text in changed.items() if key.startswith(STRING_PREFIX)}
        first=Ain6Messages().render(messages,message_edits,cfg)
        values=list(native.strings)
        for index,text in dictionary.items():
            try:
                wire=text.encode('cp932','strict')
            except UnicodeError as error:
                raise FormatError('encoding','Evenicle dictionary edit is not representable in CP932') from error
            if visible_value(wire)!=text:
                raise FormatError('encoding','Evenicle dictionary edit is not canonical')
            values[index]=wire
        output=build(first,values) if dictionary else first
        fresh=self.parse(output,config)
        if [(u.key,u.source,u.speaker) for u in fresh.units]!=[
                (u.key,changed.get(u.key,u.source),u.speaker) for u in baseline.units]:
            raise FormatError('snapshot','The Evenicle joint changes failed native reparse')
        return output
