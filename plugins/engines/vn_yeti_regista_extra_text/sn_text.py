# SPDX-License-Identifier: GPL-3.0-only
"""Read Root Double 1035581 SN.BIN without evaluating its command stream."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import re
from struct import iter_unpack, pack_into, unpack_from

from . import lzss


STOCK='47a798669abfd6c524fc67c2fa637c0bdadbda393ca6669bc6f2c3a18de6937d'
BODY='7c715921317a5ad1a64c32b87aed0f49ff4d7986db315bde2a6bd8f245975a26'
PIECES=523
MAX_MEMBER=1024**2
RAW_MESSAGE=re.compile(rb'\x45\xff\xff(.{2})(.{4})',re.S)
RAW_ROLE=re.compile(rb'\x4f\x0d\x00\x01\x00\x47\x0d\x00(.{4})',re.S)
NAME_VOICE=b'\x44\x0a'
ENDINGS={
    bytes.fromhex('4affff6affffffff49ffffffff'):'normal',
    bytes.fromhex('4affff6affffffff48ffff'):'continuation_clear',
    bytes.fromhex('6affffffff48ffff'):'continuation',
    bytes.fromhex('6affffffff4affff6affffffff49ffffffff'):'double_clear',
}
MARKUP=re.compile(r'\{[^{}]*\}|<[^<>]*>|\[[^\[\]]*\]|%%|%N|[{}<>\[\]%]')


@dataclass(frozen=True)
class Field:
    command:int
    reference:int
    start:int
    stop:int
    kind:str
    text:str
    speaker:str|None


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(value):
    return sha256(value).hexdigest()


def scenes(body):
    require(type(body) is bytes and 8368<len(body)<=lzss.MAXIMUM,'Root Double archive extent')
    offset,=unpack_from('<I',body)
    require(offset==16*PIECES and offset<len(body),'Unexpected Root Double directory')
    result=[]
    for start,length,flags,reserved in iter_unpack('<4I',body[:offset]):
        require(start==offset and not (flags or reserved) and 4<=length<=MAX_MEMBER
                and length%16==0 and start+length<=len(body),'Unowned or unsupported scenario range')
        data=body[start:start+length]
        code,=unpack_from('<I',data)
        opaque_final=len(result)==PIECES-1 and code==0 and length==8384
        require(4<=code<len(data) or opaque_final,'Invalid initial scenario instruction extent')
        result.append(data)
        offset=start+length
    require(offset==len(body) and len(result)==PIECES,'Invalid final scenario range')
    return tuple(result)


def pack_scenes(group):
    require(len(group)==PIECES,'Incorrect scenario member count')
    directory=bytearray(16*PIECES)
    start=len(directory)
    for i,scene in enumerate(group):
        require(type(scene) is bytes and 4<=len(scene)<=MAX_MEMBER and len(scene)%16==0,'Invalid scenario member alignment')
        pack_into('<2I',directory,i*16,start,len(scene))
        start+=len(scene)
    expected=bytes(directory)+b''.join(group)
    require(len(expected)<=lzss.MAXIMUM,'Scenario exceeds native LZSS output limit')
    return expected


def string_boundary(scene, position, lower):
    require(lower<position<len(scene) and scene[position-1] in (0,5),'No forward native string boundary')
    stop=scene.find(b'\0',position,min(len(scene),position+4096))
    require(position<stop,'Empty or unterminated native string')
    return stop


def analysis(scene):
    require(type(scene) is bytes and 4<=len(scene)<=MAX_MEMBER and len(scene)%16==0,'Invalid scenario size')
    entry,=unpack_from('<I',scene)
    require(4<=entry<len(scene),'Invalid scenario command start')
    roles={m.end():m for m in RAW_ROLE.finditer(scene,entry)}
    fields=[]
    held=Counter()
    pointers=set()
    for m in RAW_MESSAGE.finditer(scene,entry):
        command=m.start()
        pointer=int.from_bytes(m[2],'little')
        stop=string_boundary(scene,pointer,m.end())
        require(pointer not in pointers,'Unexpected aliased native text pointer')
        pointers.add(pointer)
        ending=next((k for tail,k in ENDINGS.items() if scene.startswith(tail,m.end())),None)
        if ending is None:
            held['noncanonical_command_suffix']+=1
            continue
        try:
            text=scene[pointer:stop].decode('ascii')
        except UnicodeDecodeError:
            require(scene[pointer:stop].decode('cp932').isprintable(),'Unknown native text encoding')
            held['non_ascii_cp932_native_raw']+=1
            continue
        require(text.isprintable(),'Unexpected in-band ASCII control')
        targets=[]
        if command in roles:
            targets.append(roles[command])
        if command-6 in roles and scene.startswith(NAME_VOICE,command-6):
            targets.append(roles[command-6])
        require(len(targets)<=1,'Ambiguous local speaker operands')
        label=None
        if targets:
            role=targets[0]
            role_pointer=int.from_bytes(role[1],'little')
            role_end=string_boundary(scene,role_pointer,role.end())
            label=scene[role_pointer:role_end].decode('ascii')
            require(len(label)<=120 and label.isprintable() and label.strip(),'Invalid attached speaker name')
        fields.append(Field(command,m.start(2),pointer,stop,ending,text,label))
    if pointers:
        require(all(f.command < min(pointers) for f in fields),'Message instruction occurs inside text data')
    return tuple(fields),held


def protected(text):
    return tuple(MARKUP.findall(text))


def patch_scene(scene,fields,translations):
    before=set()
    data=bytearray(scene)
    for field in fields:
        if field.command not in translations:
            continue
        target=translations[field.command]
        if target==field.text:
            continue
        require(type(target) is str and target.strip() and len(target)<=2000
                and target.isascii() and target.isprintable(),'Keep nonempty printable ASCII for the stock English font')
        require(protected(target)==protected(field.text),'Preserve native text controls verbatim')
        pack_into('<I',data,field.reference,len(data))
        data.extend(target.encode('ascii')+b'\0')
        before.add(field.command)
    if not before:
        return scene
    data.extend(bytes((-len(data))%16))
    require(len(data)<=MAX_MEMBER,'Edited scene exceeds native limit')
    rebuilt=bytes(data)
    reopened,held=analysis(rebuilt)
    expected=tuple((f.command,translations.get(f.command,f.text),f.kind,f.speaker) for f in fields)
    require(expected==tuple((f.command,f.text,f.kind,f.speaker) for f in reopened),'Fresh native scenario differs from authored values')
    return rebuilt
