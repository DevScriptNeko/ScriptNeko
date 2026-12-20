# SPDX-License-Identifier: GPL-3.0-only
"""Two exact Windows Unity v15 TextRefresher sets on existing serialized layout code."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import pack_into, unpack_from
from unicodedata import category

from plugins.vn_unity_container import v15_wire
from plugins.vn_unity_container.archive import _aliases, _size
from plugins.vn_unity_container.corpse_factory import packed, string
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.serialized import ObjectRecord, SerializedArchiveCodec
from plugins.vn_unity_container.serialized_v15 import Snapshot
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit


FAMILY = 'vn_higurashi_earlier_scene_labels'
FORMAT = FAMILY+':text-refresher'
ARCHIVE = FAMILY+':legacy-v15-labels'
KEY = 'menu-label'
LIMIT = 2048


@dataclass(frozen=True,slots=True)
class Edition:
    unity: str
    native_sha256: str
    size: int
    script_pointer: tuple[int,int]
    data_offset: int
    records: tuple[tuple[int,int,int],...]

    @property
    def objects(self):
        return tuple(path_id for path_id,_,_ in self.records)


EDITIONS = {
    '410890':Edition('5.2.2f1','4b174437097e80ef0596933438613a71aa00b6455d380b0176120c5379a113b0',
        76972080,(0,324),69376,((1944,76826032,84),(1945,76826120,88),(1946,76826208,68),(1947,76826280,52),
        (1968,76830040,56),(1969,76830096,56),(1974,76830968,76),(1975,76831048,56),(1980,76831920,64),
        (1983,76832392,56),(1984,76832448,64),(1987,76832920,48),(1992,76833768,48),(1993,76833816,48),
        (2113,76853456,52),(2204,76869352,76),(2209,76870240,48),(2210,76870288,72),(2215,76871176,56),
        (2220,76872040,72),(2227,76873384,72),(2228,76873456,64),(2229,76873520,80),(2230,76873600,76))),
    '472870':Edition('5.4.0f1','e21151c284438339bb9d210f617a33f41f2c9382495561d575ba5331beefeaf6',
        13157968,(1,264),49984,((1249,13030632,84),(1250,13030720,88),(1251,13030808,68),(1252,13030880,52),
        (1273,13034640,56),(1274,13034696,56),(1279,13035568,76),(1280,13035648,56),(1285,13036520,64),
        (1288,13036992,56),(1289,13037048,64),(1292,13037520,48),(1297,13038368,48),(1298,13038416,48),
        (1420,13058288,52),(1511,13074280,76),(1516,13075168,48),(1517,13075216,72),(1522,13076104,56),
        (1527,13076968,72),(1535,13078664,72),(1536,13078736,64),(1537,13078800,80),(1538,13078880,76))),
}


def parameters(config):
    values = configuration(config)
    if set(values)!={'edition','language'} or values['edition'] not in EDITIONS or values['language'] not in ('en','ja'):
        raise ValueError('Select an exact Ch.2 or Ch.3 bilingual label source')
    return EDITIONS[values['edition']],('en','ja').index(values['language'])


def visible(value):
    return (type(value) is str and bool(value.strip()) and len(value.encode('utf-8','surrogatepass'))<=768
            and all(char not in '<>{}' and not category(char).startswith('C') for char in value))


def fields(raw,edition):
    if (type(raw) is not bytes or not 48<=len(raw)<=LIMIT
            or unpack_from('<i',raw,0)!=(0,)
            or unpack_from('<q',raw,4)[0]<=0
            or unpack_from('<IiqI',raw,12)!=(1,*edition.script_pointer,0)):
        raise FormatError('variant','Unexpected legacy TextRefresher scene or script binding')
    try:
        english,offset = string(raw,32,768)
        japanese,end = string(raw,offset,768)
    except GameAssetError as error:
        raise FormatError('variant','Invalid native string extent for TextRefresher') from error
    if end!=len(raw) or not visible(english) or not visible(japanese) or raw!=raw[:32]+packed(english)+packed(japanese):
        raise FormatError('literal','Expected two complete aligned plain TextRefresher strings')
    return english,japanese


class Label:
    api_version, version, format_id = 1,'1.0.0',FORMAT

    def validate_config(self,config):
        try:
            parameters(config)
        except (TypeError,ValueError) as error:
            raise FormatError('config','Invalid legacy TextRefresher configuration') from error

    def parse(self,raw,config):
        self.validate_config(config)
        edition,index = parameters(config)
        text = fields(raw,edition)
        return Document(FORMAT,raw,(Unit(KEY,text[index],order=0),),text)

    def render(self,document,translations,config):
        if type(document) is not Document or self.parse(document.raw,config)!=document:
            raise FormatError('snapshot','Legacy TextRefresher document changed')
        if set(translations)-{KEY} or KEY in translations and not visible(translations[KEY]):
            raise FormatError('literal','The menu label must remain bounded plain text')
        if KEY not in translations:
            return document.raw
        _,index = parameters(config)
        text = list(document.state)
        text[index] = translations[KEY]
        return document.raw[:32]+b''.join(map(packed,text))


def fail(code,detail):
    raise GameAssetError(code,detail)


class LegacyLayout(SerializedArchiveCodec):
    codec_id = FAMILY+':internal-v15-layout'

    def inspect(self,source,config):
        edition,_ = parameters(config)
        size = _size(source)
        if not edition.size<=size<=edition.size+64*1024:
            fail('limit','The exact legacy scene carrier exceeded its native output budget')
        header = self.read(source,0,20)
        metadata,declared,version,offset = unpack_from('>4I',header)
        if (version!=15 or declared!=size or offset!=edition.data_offset or offset>v15_wire.MAX_PREFIX
                or header[16:20]!=bytes(4)):
            fail('variant','Unexpected legacy Unity serialized header')
        prefix = self.read(source,0,offset)
        geometry = v15_wire.parse(prefix,{'metadata_size':metadata,'physical_bytes':size,'data_offset':offset})
        if (geometry['exact_unity_label']!=edition.unity or geometry['target']!=5 or geometry['type_trees_enabled']):
            fail('variant','Unexpected legacy Unity version or serialized target')
        records = tuple(ObjectRecord(row[0],row[1],row[2],row[3],row[4],row[5],row[8],row[9])
                        for row in geometry['all_numeric_object_rows'])
        fingerprint = sha256()
        for block in self.blocks(source,0,size):
            fingerprint.update(block)
        if _size(source)!=size or self.read(source,0,offset)!=prefix:
            fail('conflict','The legacy Unity serialized file changed during capture')
        state = Snapshot(size,15,edition.unity,5,offset,20,prefix[20:20+metadata],prefix,records,fingerprint.hexdigest())
        return ArchiveIndex(self.codec_id,tuple(ArchiveMember(f'object-{row.ordinal:06}',self.name(row),row.size,row)
                                                for row in records),state)


class LegacyLabelsArchive:
    api_version = 1
    batch_read_api_version = 1
    version = '1.0.0'
    codec_id = ARCHIVE
    can_write = True

    def __init__(self):
        self.layout = LegacyLayout()

    @staticmethod
    def validate_config(config):
        try:
            parameters(config)
        except (TypeError,ValueError) as error:
            raise GameAssetError('config','Invalid legacy TextRefresher source') from error

    def inspect(self,source,config):
        self.validate_config(config)
        edition,language = parameters(config)
        full = self.layout.inspect(source,config)
        selected = []
        desired = set(edition.objects)
        for member in full.members:
            record = member.state
            if record.path_id not in desired:
                continue
            if record.class_id!=114 or not 48<=member.size<=LIMIT:
                fail('variant','A legacy menu object has an unexpected type or extent')
            value = self.layout.read(source,full.state.data_offset+record.relative_offset,member.size)
            try:
                fields(value,edition)
            except (FormatError,GameAssetError) as error:
                raise GameAssetError('variant','Invalid legacy menu strings in the captured scene') from error
            selected.append(member)
        if {item.state.path_id for item in selected}!=desired:
            fail('variant','Exact legacy menu objects are missing')
        if full.state.source_sha256!=edition.native_sha256:
            self.check_derivative(source,full.state,selected,edition,language)
        return ArchiveIndex(self.codec_id,tuple(selected),full)

    def check_derivative(self,source,state,selected,edition,language):
        if state.size<=edition.size:
            fail('edition','Expected exact legacy stock or its canonical appended label edit')
        stock_coordinates = dict((path,(offset,size)) for path,offset,size in edition.records)
        restored_prefix = bytearray(state.prefix)
        pack_into('>I',restored_prefix,4,edition.size)
        cursor = edition.size-state.data_offset
        appended = 0
        for member in selected:
            record = member.state
            offset,width = stock_coordinates[record.path_id]
            if (record.relative_offset,record.size)==(offset,width):
                continue
            padding = (-cursor)%8
            if (record.relative_offset!=cursor+padding or
                    self.layout.read(source,state.data_offset+cursor,padding)!=bytes(padding)):
                fail('edition','Legacy menu derivative does not use its canonical append-only layout')
            original = self.layout.read(source,state.data_offset+offset,width)
            edited = self.layout.read(source,state.data_offset+record.relative_offset,record.size)
            self.check_replacement(original,edited,edition,language)
            if edited==original:
                fail('edition','A legacy menu derivative duplicates an unchanged original body')
            pack_into('<I',restored_prefix,record.offset_field,offset)
            pack_into('<I',restored_prefix,record.size_field,width)
            cursor = record.relative_offset+record.size
            appended += 1
        fingerprint = sha256(restored_prefix)
        for block in self.layout.blocks(source,state.data_offset,edition.size-state.data_offset):
            fingerprint.update(block)
        if not appended or cursor+state.data_offset!=state.size or fingerprint.hexdigest()!=edition.native_sha256:
            fail('edition','Expected exact legacy stock outside the appended menu objects')

    def checked(self,source,index,config):
        fresh = self.inspect(source,config)
        if (type(index) is not ArchiveIndex or index!=fresh or type(index.state) is not ArchiveIndex
                or index.state.state!=fresh.state.state):
            fail('conflict','Legacy menu archive differs from its exact snapshot')
        return fresh

    def read_member(self,source,index,member_key,output,config):
        fresh = self.checked(source,index,config)
        fresh.member(member_key)
        self.layout.read_member(source,fresh.state,member_key,output,config)

    def read_members(self,source,index,member_keys,open_output,config):
        if type(member_keys) is not tuple or len(member_keys)>24:
            fail('contract','Expected a bounded legacy label read batch')
        fresh = self.checked(source,index,config)
        for key in member_keys:
            fresh.member(key)
        self.layout.read_members(source,fresh.state,member_keys,open_output,config)

    @staticmethod
    def check_replacement(original,edited,edition,language):
        try:
            before,after = fields(original,edition),fields(edited,edition)
        except (FormatError,GameAssetError) as error:
            raise GameAssetError('variant','Invalid legacy menu replacement') from error
        if original[:32]!=edited[:32] or before[1-language]!=after[1-language]:
            fail('metadata','Legacy menu edit changed its scene binding or other language')

    def rebuild(self,source,index,replacements,output,config):
        fresh = self.checked(source,index,config)
        edition,language = parameters(config)
        if fresh.state.state.source_sha256!=edition.native_sha256:
            fail('edition','Rebuilding requires the exact legacy stock source')
        try:
            incoming = mapping(replacements,len(edition.objects))
        except ValueError as error:
            raise GameAssetError('mapping','Invalid legacy menu replacement mapping') from error
        frozen = {}
        for key,stream in incoming.items():
            member = fresh.member(key)
            if _aliases(stream,source) or _aliases(stream,output) or not 48<=_size(stream)<=LIMIT:
                fail('variant','A legacy menu replacement violates the native stream bound')
            original = self.layout.read(source,fresh.state.state.data_offset+member.state.relative_offset,member.size)
            edited = self.layout.read(stream,0,_size(stream))
            self.check_replacement(original,edited,edition,language)
            frozen[key] = BytesIO(edited)
        self.layout.rebuild(source,fresh.state,frozen,output,config)
