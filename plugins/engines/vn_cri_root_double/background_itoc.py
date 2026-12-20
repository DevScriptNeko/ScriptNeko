# SPDX-License-Identifier: GPL-3.0-only
"""Root Double unprotected Steam 1035581 background and sprite containers."""
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from struct import unpack_from

from plugins.vn_cri_iwaihime import cpk, crilayla, texture
from scriptneko.sdk import ArchiveIndex, ArchiveMember, ImageDocument, ImageFrame
from .positioned_xtx import positioned_layout, texture_slots

ARCHIVE = 'vn_cri_root_double:background-itoc-1035581'
IMAGE = 'vn_cri_root_double:background-xtx-1035581'
IMAGE_CONFIG = {'variant': 'root-double-1035581-background-texture-v1'}
VARIANT = 'root-double-1035581-background-itoc-v1'
RECORDS = 5380
NATIVE_COUNTS = {'background': 12127, 'sprite': 5380}


def require(condition, message):
    if not condition:
        cpk.fail('variant', message)


@dataclass(frozen=True)
class View:
    record: int
    child: int
    offset: int
    length: int
    header: bytes


@dataclass(frozen=True)
class IndexedBackground:
    outer: cpk.Snapshot
    kind: str
    views: tuple[tuple[View, ...], ...]


def native_index(source):
    length = cpk.size(source)
    require(4096 < length <= cpk.MAX_ARCHIVE, 'Root Double archive exceeds the bounded extent')
    header, _ = cpk.one_row_packet(cpk.read(source, 0, cpk.ALIGNMENT), 0, b'CPK ')
    cpk.require_fields(header, {'ContentOffset':6, 'ContentSize':6, 'ItocOffset':6, 'ItocSize':6,
                                'EnabledPackedSize':6, 'EnabledDataSize':6, 'Files':4,
                                'Version':2, 'Revision':2, 'Align':2})
    forbidden = ('TocOffset', 'EtocOffset', 'HtocOffset', 'GtocOffset', 'HgtocOffset', 'EnableTocCrc',
                 'EnableFileCrc', 'CrcMode', 'CrcTable', 'TocCrc', 'ItocCrc', 'GtocCrc', 'Codec')
    require(not any(header.get(key) and header[key].value for key in forbidden) and
            tuple(header[key].value for key in ('Version','Revision','Align','ItocOffset','Files'))
            == (7,1,cpk.ALIGNMENT,cpk.ALIGNMENT,RECORDS), 'Expected stock clear Root Double background metadata')
    start = header['ContentOffset'].value
    require(cpk.ALIGNMENT * 2 <= start <= min(length, cpk.CHUNK) and start % cpk.ALIGNMENT == 0,
            'Root Double CPK content start is outside its qualified alignment')
    prefix = cpk.read(source,0,start)
    index_size = cpk.PACKET.size + cpk.PACKET.unpack_from(prefix,cpk.ALIGNMENT)[2]
    require(cpk.PACKET.size <= index_size <= start-cpk.ALIGNMENT and header['ItocSize'].value == index_size,
            'Root Double ITOC packet disagrees with the archive header')
    index, table_start = cpk.one_row_packet(prefix,cpk.ALIGNMENT,b'ITOC')
    cpk.require_fields(index, {'FilesL':4, 'FilesH':4, 'DataL':11, 'DataH':11})
    cursor = table_start
    rows = []
    for tag,width in (('L',2),('H',4)):
        offset, size = unpack_from('>2I',prefix,index['Data'+tag].position)
        position = table_start+offset
        require(cursor <= position <= position+size <= cpk.ALIGNMENT+index_size,
                'Root Double ITOC size table is outside the physical directory')
        found,_ = cpk.table(prefix,position,size)
        require(len(found) == index['Files'+tag].value, 'Root Double ITOC count disagrees with its table')
        for row in found:
            cpk.require_fields(row, {'ID':2, 'FileSize':width, 'ExtractSize':width})
            rows.append(row)
        cursor = position + size
    require(len(rows) == RECORDS, 'Root Double native count changed')
    records = []
    cursor = start
    for ordinal,row in enumerate(sorted(rows,key=lambda fields:fields['ID'].value)):
        stored,native = row['FileSize'],row['ExtractSize']
        require(row['ID'].value==ordinal and 32 < stored.value <= cpk.MAX_MEMBER
                and 32 < native.value <= cpk.MAX_MEMBER and cursor+stored.value <= length,
                'Root Double archive contains an invalid entry extent')
        records.append(cpk.Record(cursor,stored.value,native.value,stored,native,None))
        cursor += cpk.aligned(stored.value)
    packed,stored,aligned = (header[key] for key in ('EnabledPackedSize','EnabledDataSize','ContentSize'))
    require(sum(record.stored for record in records)==stored.value and sum(record.native for record in records)==packed.value
            and len({record.size_field.position for record in records})==RECORDS
            and records[-1].start+records[-1].stored==length and cursor-start==aligned.value,
            'Root Double CPK size totals do not match the physical archive')
    return cpk.Snapshot(length,prefix,stored,packed,aligned,tuple(records),False)


def body_for(source, record, check):
    stock = cpk.read(source,record.start,record.stored)
    compressed = stock.startswith(crilayla.MAGIC)
    body = crilayla.unpack(stock,check) if compressed else stock
    require(len(body)==record.native, 'Root Double entry expanded to a different size')
    return compressed, body


def views_for(index, body, kind):
    if kind=='sprite':
        layout = texture.layout(body[:32],len(body))
        require(layout.mode==2 and layout.offset==0, 'Root Double sprite must be a direct BC3 texture')
        return (View(index,0,0,len(body),body[:32]),)
    try:
        slots = texture_slots(body[:256],len(body))
    except ValueError as error:
        raise cpk.GameAssetError('variant', 'Invalid Root Double background texture table') from error
    require(1 <= len(slots) <= 3, 'Unexpected number of Root Double child textures')
    first, first_size = slots[0]
    parent = texture.layout(body[first:first+32],first_size)
    result = []
    for ordinal,(offset,size) in enumerate(slots):
        head = body[offset:offset+32]
        if any(head[24:32]):
            positioned_layout(head,size,parent)
        else:
            require(texture.layout(head,size).offset==0, 'Root Double nested texture must have a direct XTX header')
        result.append(View(index,ordinal,offset,size,head))
    return tuple(result)


class RootDoubleBackground(cpk.IwaihimeCpk):
    codec_id = ARCHIVE

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and set(config)=={'variant','kind'} and config['variant']==VARIANT
                and config['kind'] in NATIVE_COUNTS, 'Select an exact Root Double image archive')

    def inspect(self, source, config):
        self.validate_config(config)
        root = native_index(source)
        kind = config['kind']
        members, views = [], []
        for ordinal,record in enumerate(root.records):
            self.check()
            if kind=='sprite':
                require(record.native==record.stored, 'Root Double sprite CPK must remain stored')
                head = cpk.read(source,record.start,32)
                require(texture.layout(head,record.native).mode==2, 'Unexpected Root Double sprite shape')
                children = (View(ordinal,0,0,record.native,head),)
            else:
                _,body = body_for(source,record,self.check)
                children = views_for(ordinal,body,kind)
            key = f'{ordinal:05d}'
            members.append(ArchiveMember(key,f'images/{key}.xtx',record.stored,ordinal))
            views.append(children)
        require(sum(map(len,views))==NATIVE_COUNTS[kind], 'Root Double native image count changed')
        return ArchiveIndex(self.codec_id,tuple(members),IndexedBackground(root,kind,tuple(views)))

    def snapshot(self, source, index, config):
        self.validate_config(config)
        require(type(index) is ArchiveIndex and index.codec_id==self.codec_id
                and type(index.state) is IndexedBackground and index.state.kind==config['kind'],
                'Expected the original Root Double image archive index')
        state = index.state.outer
        require(cpk.size(source)==state.source_size and cpk.read(source,0,len(state.prefix))==state.prefix,
                'Root Double image metadata changed after inspecting the archive')
        return state

    def read_members(self, source, index, keys, open_output, config):
        root = self.snapshot(source,index,config)
        for key in keys:
            record = root.records[index.member(key).state]
            with open_output(key) as target:
                self.copy(source,target,record.start,record.stored)

    def read_member(self, source, index, key, output, config):
        root = self.snapshot(source,index,config)
        record = root.records[index.member(key).state]
        self.copy(source,output,record.start,record.stored)

    def rebuild(self, source, index, replacements, output, config):
        root = self.snapshot(source,index,config)
        updated = {}
        for key,stream in replacements.items():
            self.check()
            ordinal = index.member(key).state
            record = root.records[ordinal]
            amount = cpk.size(stream)
            require(32 < amount <= cpk.MAX_MEMBER, 'Root Double replacement exceeds its member limit')
            candidate = cpk.read(stream,0,amount)
            original = cpk.read(source,record.start,record.stored)
            compressed = original.startswith(crilayla.MAGIC)
            require(compressed==candidate.startswith(crilayla.MAGIC), 'Root Double texture compression changed')
            expanded = crilayla.unpack(candidate,self.check) if compressed else candidate
            require(len(expanded)==record.native and views_for(ordinal,expanded,config['kind'])==index.state.views[ordinal],
                    'Preserve the original Root Double texture geometry and placement')
            if candidate!=original:
                updated[ordinal] = (stream,amount,len(expanded))
        self.rebuild_entries(source,root,updated,output)


class RootDoubleBackgroundImage(texture.IwaihimeImage):
    codec_id = IMAGE
    base_settings = {'variant':texture.VARIANT}

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)==IMAGE_CONFIG, 'Select the original Root Double XTX image')

    def unpack(self, raw):
        compressed = raw.startswith(crilayla.MAGIC)
        plain = crilayla.unpack(raw,self.check) if compressed else raw
        kind = 'sprite' if plain.startswith(texture.SIGNATURE) else 'background'
        return compressed,plain,views_for(0,plain,kind)

    @staticmethod
    def normalized(raw, view):
        leaf = raw[view.offset:view.offset+view.length]
        return leaf[:24]+bytes(8)+leaf[32:] if any(view.header[24:32]) else leaf

    @staticmethod
    def key(view):
        return f'texture-{view.child}'

    def decode(self, raw, config):
        self.validate_config(config)
        _,plain,views = self.unpack(raw)
        codec = texture.IwaihimeImage(self.cancellation)
        frames = []
        for view in views:
            decoded = codec.decode(self.normalized(plain,view),self.base_settings)
            frame, = decoded.frames
            frames.append(ImageFrame(self.key(view),frame.png,frame.width,frame.height))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id==self.codec_id and isinstance(replacements,Mapping),
                'Expected the original Root Double image')
        if not replacements:
            return document.raw
        compressed,plain,views = self.unpack(document.raw)
        by_key = {self.key(view):view for view in views}
        known = {frame.frame_id:frame for frame in document.frames}
        require(not replacements.keys()-by_key.keys() and set(known)==set(by_key),'Root Double texture set changed')
        image = texture.IwaihimeImage(self.cancellation)
        updated = bytearray(plain)
        for key,png in replacements.items():
            view = by_key[key]
            leaf = self.normalized(plain,view)
            frame = known[key]
            wrapped = ImageDocument(texture.IMAGE,leaf,(ImageFrame('texture',frame.png,frame.width,frame.height),))
            revised = image.encode(wrapped,{'texture':png},self.base_settings)
            updated[view.offset:view.offset+view.length] = view.header+revised[32:]
        if updated==plain:
            return document.raw
        return crilayla.pack(bytes(updated),self.check) if compressed else bytes(updated)
