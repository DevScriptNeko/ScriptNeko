# SPDX-License-Identifier: GPL-3.0-only
"""Read and rebuild qualified independent sprites in Dal Segno CRXB archives."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct, pack_into
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .dal_segno_crm_image import WRAPPER, unwrap, setup_image
from .ending_pck import aliases, read, size, write

CODEC='vn_circus_crx:dal-segno-independent-sprite-archive'
VARIANT='dal-segno-crxb-independent-native-archive-v1'
HEADER=Struct('<4sIII')
RECORD=Struct('<II24s')
PAIR=Struct('<II')
MAX=96*1024**2


@dataclass(frozen=True, slots=True)
class Slot:
    ordinal: int
    offset: int
    extent: int
    name: str
    base: int | None
    delta: int | None
    marker: bytes


@dataclass(frozen=True, slots=True)
class Native:
    directory: bytes
    slots: tuple
    physical: tuple


class SpriteArchive:
    api_version=1
    version='1.0.0'
    codec_id=CODEC
    can_write=True
    batch_read_api_version=1

    def __init__(self, check=lambda:None):
        self.check=check

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact Dal Segno independent sprite archive')

    def inspect(self, source, config):
        self.validate_config(config)
        length=size(source)
        if not 16 + 32 + 46 <= length <= MAX:
            raise GameAssetError('limit','Native sprite archive exceeds its explicit extent')
        signature,version,count,dimensions=HEADER.unpack(read(source,0,16))
        table_end=16+32*count
        if (signature,version,dimensions)!=(b'CRXB',1,0x04000400) or not 1<=count<=512 or table_end>=length:
            raise GameAssetError('layout','Unrecognized native sprite archive layout')
        directory=read(source,0,table_end)
        rows=tuple(RECORD.iter_unpack(directory[16:]))
        physical=tuple(sorted(range(count),key=lambda n:rows[n][0]))
        offsets=[rows[n][0] for n in physical]
        if offsets[0]!=table_end or offsets[-1]>=length or len(set(offsets))!=count:
            raise GameAssetError('layout','Invalid sprite physical extents')
        bounds=dict(zip(offsets,offsets[1:]+[length],strict=True))
        slots=[]
        base_use, delta_use=set(),set()
        for n,(offset,opaque,wire) in enumerate(rows):
            self.check()
            extent=bounds[offset]-offset
            name,separator,tail=wire.partition(b'\0')
            if not separator or any(tail) or not name.endswith(b'.CRX') or opaque%128!=56:
                raise GameAssetError('layout','Unexpected sprite name or physical directory record')
            try:
                label=name.decode('ascii')
            except UnicodeDecodeError as e:
                raise GameAssetError('layout','Sprite names must use exact portable ASCII') from e
            if any(not(ch.isalnum() or ch in '-_.') for ch in label):
                raise GameAssetError('layout','Sprite name contains an unsupported character')
            prefix=read(source,offset,min(extent,76))
            base=delta=None
            marker=prefix[:4]
            if marker==b'CRXG':
                self.validate_wire(source,offset,extent,prefix,0)
            else:
                if marker!=b'CRXD' or extent<44:
                    raise GameAssetError('layout','Unsupported native sprite variant')
                base,disk=PAIR.unpack_from(prefix,4)
                if base>=count or disk!=rows[base][0] or prefix[12:32].split(b'\0')[0]!=rows[base][2].split(b'\0')[0]:
                    raise GameAssetError('layout','Native sprite base pointers disagree')
                base_use.add(base)
                marker=prefix[32:36]
                if marker==b'CRXJ' and extent==44:
                    delta,disk=PAIR.unpack_from(prefix,36)
                    if delta>=count or disk!=rows[delta][0]:
                        raise GameAssetError('layout','Native shared sprite pointers disagree')
                    delta_use.add(delta)
                    marker=b'CRXJ'
                elif marker==b'CRXG':
                    self.validate_wire(source,offset+32,extent-32,prefix[32:],2)
                    marker=b'CRXD'
                else:
                    raise GameAssetError('layout','Unsupported native sprite delta')
            slots.append(Slot(n,offset,extent,label,base,delta,marker))
        if any(slots[n].marker!=b'CRXG' for n in base_use) or any(slots[n].marker!=b'CRXD' for n in delta_use):
            raise GameAssetError('layout','Sprite graph addresses invalid physical targets')
        members=[]
        for slot in slots:
            n=slot.ordinal
            editable=(slot.marker==b'CRXG' and n not in base_use or slot.marker==b'CRXD' and n not in delta_use)
            if editable:
                amount=(slot.extent if slot.base is None else slots[slot.base].extent + slot.extent - 32)+WRAPPER.size
                name='editable/'+slot.name
            else:
                # Exact native payload minus relocation fields is invariant through export.
                amount=slot.extent
                name='linked/'+slot.name
            members.append(ArchiveMember(f'sprite-{n:03d}',name,amount,state=editable))
        return ArchiveIndex(CODEC,tuple(members),Native(directory,tuple(slots),physical))

    @staticmethod
    def validate_wire(source, offset, extent, prefix, mode):
        if (not 46<=extent<=8*1024**2 or len(prefix)<44 or prefix[:4]!=b'CRXG'
                or prefix[12:20]!=bytes((3,0,17,0,1,0,mode,0))
                or prefix[20:24]!=bytes((1,0,0,0))
                or int.from_bytes(prefix[40:44],'little')!=extent-44
                or read(source,offset+extent-2,2)!=bytes(2)):
            raise GameAssetError('layout','Unsupported bounded native sprite descriptor')

    def current(self, source, index, config):
        exact=self.inspect(source,config)
        if type(index) is not ArchiveIndex or exact!=index or exact.state!=index.state:
            raise GameAssetError('snapshot','Sprite directory changed after inspection')
        return exact

    @staticmethod
    def member_bytes(source, exact, member):
        n=int(member.key.rsplit('-',1)[1])
        slot=exact.state.slots[n]
        body=read(source,slot.offset,slot.extent)
        if member.state:
            if slot.base is None:
                return WRAPPER.pack(b'DSC1',len(body),0)+body
            base=exact.state.slots[slot.base]
            physical=read(source,base.offset,base.extent)
            return WRAPPER.pack(b'DSC1',len(physical),len(body)-32)+physical+body[32:]
        if slot.base is None:
            return body
        payload=bytearray(body)
        pack_into('<I',payload,8,0)
        if slot.delta is not None:
            pack_into('<I',payload,40,0)
        return bytes(payload)

    def read_member(self, source, index, key, output, config):
        if aliases(source,output):
            raise GameAssetError('stream','Sprite extraction destination aliases its source')
        fresh=self.current(source,index,config)
        write(output,self.member_bytes(source,fresh,fresh.member(key)))

    def read_members(self, source, index, keys, open_output, config):
        if (type(keys) is not tuple or len(keys)>512 or any(type(key) is not str for key in keys)
                or len(set(keys))!=len(keys) or not callable(open_output)):
            raise GameAssetError('contract','Sprite extraction batch is invalid')
        fresh=self.current(source,index,config)
        members=tuple(fresh.member(k) for k in keys)
        for m in members:
            self.check()
            raw=self.member_bytes(source,fresh,m)
            with open_output(m.key) as output:
                if aliases(source,output):
                    raise GameAssetError('stream','Sprite extraction output aliases its source')
                write(output,raw)
            if self.member_bytes(source,fresh,m)!=raw:
                raise GameAssetError('snapshot','Sprite data changed during extraction')

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements,Mapping) or aliases(source,output) or size(output):
            raise GameAssetError('stream','Sprite rebuild requires independent streams and an empty destination')
        fresh=self.current(source,index,config)
        native=fresh.state
        choices={}
        for key,replacement in replacements.items():
            member=fresh.member(key)
            n=int(key.rsplit('-',1)[1])
            slot=native.slots[n]
            if not member.state or aliases(replacement,source) or aliases(replacement,output):
                raise GameAssetError('variant','The replacement is not an independently editable sprite')
            old,old_delta=unwrap(self.member_bytes(source,fresh,member))
            base,delta=unwrap(read(replacement,0,size(replacement))) if size(replacement)<=8*1024**2 else (b'',b'')
            if slot.base is None:
                if delta or base[:40]!=old[:40]:
                    raise GameAssetError('layout','The base sprite descriptor or delta binding changed')
                setup_image(base,0)
                choices[n]=base
            else:
                if base!=old or delta[:40]!=old_delta[:40]:
                    raise GameAssetError('layout','The sprite replacement changed its linked base or native delta rectangle')
                setup_image(delta,2)
                choices[n]=read(source,slot.offset,32)+delta
        output_directory=bytearray(native.directory)
        offsets={}
        position=len(output_directory)
        for n in native.physical:
            slot=native.slots[n]
            offsets[n]=position
            pack_into('<I',output_directory,16+32*n,position)
            position+=len(choices[n]) if n in choices else slot.extent
            if position>MAX:
                raise GameAssetError('limit','Rebuilt sprite archive exceeds its explicit extent')
        write(output,bytes(output_directory))
        for n in native.physical:
            self.check()
            slot=native.slots[n]
            body=bytearray(choices[n] if n in choices else read(source,slot.offset,slot.extent))
            if slot.base is not None:
                pack_into('<I',body,8,offsets[slot.base])
            if slot.delta is not None:
                pack_into('<I',body,40,offsets[slot.delta])
            write(output,bytes(body))
        self.current(source,fresh,config)
