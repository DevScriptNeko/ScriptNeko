# SPDX-License-Identifier: GPL-3.0-only
"""Exact Evenicle v2 map archive: edit unique physical raster members, preserve aliases."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from .afa2 import Afa2Archive, aliases, read, size, write
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .map_raster import PNG_MAGIC, png_chunks, png_pixels, qnt_pixels


ARCHIVE_ID = 'vn_alicesoft_system4:evenicle-map-aar2'
ARCHIVE_CONFIG = {'variant': 'evenicle-steam-aar2-fixed-directory-raw-map-raster'}
INDEX_SIZE = 535024
ROW_COUNT = 5838
PHYSICAL_COUNT = 2880
LIMIT = 384*1024**2
RASTER_LIMIT = 8*1024**2
ALIAS = 0xffffffff


@dataclass(frozen=True)
class Extent:
    ordinal: int
    directory_row: int
    first: int
    amount: int
    suffix: str


@dataclass(frozen=True)
class Layout:
    directory: bytes
    physical: tuple[Extent,...]
    length: int
    alias_totals: tuple


class EvenicleMapArchive(Afa2Archive):
    codec_id=ARCHIVE_ID

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=ARCHIVE_CONFIG:
            raise GameAssetError('config', 'Select the known Evenicle map archive layout')

    def inspect(self, source,config):
        self.validate_config(config)
        length=size(source)
        if not INDEX_SIZE<length<=LIMIT:
            raise GameAssetError('limit', 'Evenicle map archive size exceeds its bound')
        directory=read(source,0,INDEX_SIZE)
        if struct.unpack_from('<4sIII',directory)!=(b'AAR\0',2,ROW_COUNT,INDEX_SIZE):
            raise GameAssetError('variant', 'Expected the installed Evenicle AAR2 map layout')
        next_row=12
        opaque_names,link_labels,extents,members={},{},[],[]
        for ordinal in range(ROW_COUNT):
            self.check()
            if next_row+14>INDEX_SIZE:
                raise GameAssetError('index', 'Truncated Evenicle AAR2 directory row')
            first,amount,kind=struct.unpack_from('<III',directory,next_row)
            try:
                label_end=directory.index(0,next_row+12)
                row_end=directory.index(0,label_end+1)
            except ValueError as error:
                raise GameAssetError('index', 'Unterminated Evenicle AAR2 metadata') from error
            label=directory[next_row+12:label_end]
            target=directory[label_end+1:row_end]
            if not label or len(label)>512 or len(target)>512 or label in opaque_names:
                raise GameAssetError('index', 'Invalid or duplicate Evenicle AAR2 label')
            opaque_names[label]=kind
            if kind==ALIAS:
                if first or amount or not target:
                    raise GameAssetError('index', 'Invalid Evenicle AAR2 alias storage')
                link_labels[label]=target
            else:
                if kind not in (0,1) or target or not INDEX_SIZE<=first<first+amount<=length:
                    raise GameAssetError('extent', 'Invalid Evenicle AAR2 physical range')
                header=read(source,first,min(amount,8))
                suffix=''
                if kind==1:
                    if header==b'QNT\0\x02\0\0\0':
                        suffix='qnt'
                    elif header==PNG_MAGIC:
                        suffix='png'
                elif not header.startswith(b'ZLB\0'):
                    raise GameAssetError('layout', 'Expected known Evenicle compressed data envelope')
                extent=Extent(ordinal,next_row,first,amount,suffix)
                extents.append(extent)
                if suffix:
                    if amount>RASTER_LIMIT:
                        raise GameAssetError('limit', 'Evenicle map raster size exceeds its bound')
                    key=f'map-{ordinal:06d}'
                    members.append(ArchiveMember(key,f'{key}.{suffix}',amount,state=extent))
            next_row=row_end+1
        targets=Counter(opaque_names.get(target) for target in link_labels.values())
        physical=tuple(sorted(extents,key=lambda extent:extent.first))
        starts=[INDEX_SIZE]+[extent.first+extent.amount for extent in physical]
        successors=[extent.first for extent in physical]+[length]
        if (next_row!=INDEX_SIZE or len(physical)!=PHYSICAL_COUNT or starts!=successors
                or targets!={1:2496,0:462} or len(set(link_labels.values()))!=780
                or Counter(member.state.suffix for member in members)!={'qnt':1565,'png':10}):
            raise GameAssetError('layout', 'Evenicle map rows, aliases or physical partition changed')
        return ArchiveIndex(self.codec_id,tuple(members),Layout(directory,physical,length,tuple(sorted(targets.items()))))

    def checked(self,source,index,config):
        fresh=self.inspect(source,config)
        if (type(index) is not ArchiveIndex or fresh!=index or fresh.state!=index.state
                or any(old.state!=new.state for old,new in zip(index.members,fresh.members,strict=True))):
            raise GameAssetError('snapshot', 'Evenicle map archive index changed')
        return fresh

    def read_members(self,source,index,keys,open_output,config):
        if (type(index) is not ArchiveIndex or type(keys) is not tuple or len(keys)>len(index.members)
                or any(type(key) is not str for key in keys) or len(set(keys))!=len(keys) or not callable(open_output)):
            raise GameAssetError('contract', 'Expected a unique batch of Evenicle map members')
        fresh=self.checked(source,index,config)
        for key in keys:
            member=fresh.member(key)
            native=read(source,member.state.first,member.size)
            with open_output(key) as output:
                if aliases(source,output):
                    raise GameAssetError('stream', 'Map output must be separate from input')
                write(output,native)
            if read(source,member.state.first,member.size)!=native:
                raise GameAssetError('conflict', 'Evenicle map member changed during read')
        self.checked(source,index,config)

    def read_member(self,source,index,key,output,config):
        member=self.checked(source,index,config).member(key)
        if aliases(source,output):
            raise GameAssetError('stream', 'Map output must be separate from input')
        self.copy(source,member.state.first,member.size,output)

    def rebuild(self,source,index,replacements,output,config):
        if not isinstance(replacements,Mapping) or aliases(source,output) or size(output):
            raise GameAssetError('stream', 'Map rebuild needs an empty independent output')
        fresh=self.checked(source,index,config)
        changed={}
        for key,stream in replacements.items():
            member=fresh.member(key)
            extent=member.state
            count=size(stream)
            if not 0<count<=RASTER_LIMIT or aliases(stream,source) or aliases(stream,output):
                raise GameAssetError('stream', 'Invalid Evenicle map replacement stream')
            stock=read(source,extent.first,extent.amount)
            new=read(stream,0,count)
            if new==stock:
                continue
            pixels=png_pixels if extent.suffix=='png' else qnt_pixels
            if pixels(new)[:2]!=pixels(stock)[:2]:
                raise GameAssetError('geometry', 'Replacement changes Evenicle map member dimensions')
            if extent.suffix=='png':
                old_chunks,new_chunks=png_chunks(stock),png_chunks(new)
                same_format=old_chunks[:-2]==new_chunks[:-2] and old_chunks[-1]==new_chunks[-1]
            else:
                same_format=(stock[:36]==new[:36] and stock[44:68]==new[44:68]
                    and bool(any(stock[40:44]))==bool(any(new[40:44])))
            if not same_format:
                raise GameAssetError('layout', 'Replacement changes protected Evenicle map metadata')
            changed[extent.ordinal]=new
        if not changed:
            if self.copy(source,0,fresh.state.length,output)!=self.copy(source,0,fresh.state.length):
                raise GameAssetError('conflict', 'Evenicle map archive changed during no-op export')
            self.checked(source,index,config)
            return
        directory=bytearray(fresh.state.directory)
        offset=INDEX_SIZE
        for extent in fresh.state.physical:
            count=len(changed[extent.ordinal]) if extent.ordinal in changed else extent.amount
            struct.pack_into('<II',directory,extent.directory_row,offset,count)
            offset+=count
        if offset>LIMIT:
            raise GameAssetError('limit', 'Evenicle map rebuild exceeds its bound')
        write(output,bytes(directory))
        for extent in fresh.state.physical:
            if extent.ordinal in changed:
                write(output,changed[extent.ordinal])
            else:
                observed=self.copy(source,extent.first,extent.amount,output)
                if observed!=self.copy(source,extent.first,extent.amount):
                    raise GameAssetError('conflict', 'Untouched Evenicle map extent changed during export')
        if size(output)!=offset:
            raise GameAssetError('integrity', 'Evenicle map output does not match the rebuilt native directory')
        self.checked(source,index,config)
