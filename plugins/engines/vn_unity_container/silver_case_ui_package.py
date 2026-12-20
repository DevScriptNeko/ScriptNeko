# SPDX-License-Identifier: GPL-3.0-only
"""Exact carrier bindings for The Silver Case class-114 UI Text components."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import struct

from .archive import _aliases, _size, _write
from .native_crunch import CrunchInfo, inspect as inspect_crunch
from .projection import Projection
from .coffee2_stream_package import TextRecord
from .freeze import configuration, mapping
from .grasshopper_native import (
    GrasshopperScenePackage, GrasshopperSerialized, SCENE_VARIANT, V15_VARIANT, fail,
)
from .silver_case_resources import EXTRA_VARIANT, SilverCaseResourcePackage
from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError
from .v15_wire import Reader, Refusal
from .silver_case_ui_text import CONFIG, MAX_LITERAL_BYTES, PREFIX_BYTES, SilverCaseUiText, parse_native

ROOT_ID='vn_unity_container:silver-case-resource-ui'
SCENE_ID='vn_unity_container:silver-case-scene-ui'
STANDALONE_ID='vn_unity_container:silver-case-level-ui'
VARIANT='silver-case-unity54-selected-ui-v1'
NATIVE={'variant':V15_VARIANT,'unity_version':'5.4.1p4'}
MAX_OBJECT=256+MAX_LITERAL_BYTES
ROOT_FILES=frozenset({'resources.assets'})
SCENE_FILES=frozenset({'level1','sharedassets6.assets'})
STANDALONE_FILES=frozenset({'level2','level3','level4','level5','level6'})


def selected(config, names, grouped):
    expected={'variant','asset_file','ui_members'} | ({'unity_version','resource_files','text_members'} if grouped else set())
    if not isinstance(config, Mapping) or set(config) != expected or config['variant']!=VARIANT:
        fail('config','Select the exact Silver Case UI carrier kind')
    asset=config['asset_file']
    if type(asset) is not str or asset not in {'TheSilverCase_Data/' + name for name in names}:
        fail('config','Select a verified Silver Case UI carrier')
    ids=config['ui_members']
    if (type(ids) not in (tuple,list) or not 1<=len(ids)<=200
            or any(type(i) is not int or not 1<=i<=1000000 for i in ids) or len(set(ids))!=len(ids)):
        fail('config','Select exact distinct native UI component IDs')
    return set(ids)


def externals(index):
    """Resolve only exact native external names in table order."""
    state = index.state
    last = state.records[-1]
    reader = Reader(state.metadata)
    reader.pos = last.size_field + 13 - state.header_size
    for _ in range(reader.count(25000)):
        reader.number('i')
        reader.align()
        reader.number('q')
    files = []
    for _ in range(reader.count(256)):
        if reader.string(4096):
            fail('variant','Unexpected leading external path')
        reader.take(16)
        reader.number('i')
        files.append(reader.string(4096).decode('utf8', 'strict'))
    reader.string(65536)
    if reader.pos != len(state.metadata):
        fail('variant','Unexpected native external table suffix')
    return files


def resolve(file_id, files):
    return files[file_id - 1] if 0 < file_id <= len(files) else None


def checked_object(raw, files):
    try:
        body=parse_native(raw)
        file_id, path=struct.unpack_from('<iq',raw,16)
        if path != 1709 or resolve(file_id,files)!='globalgamemanagers.assets':
            fail('variant','Native UI script pointer does not resolve to UnityEngine.UI.Text')
        return body
    except FormatError as error:
        raise GameAssetError('variant','Selected native UI object does not match exact structure') from error


def verify_replacement(original, raw):
    adapter=SilverCaseUiText()
    try:
        before, after=(adapter.parse(value,CONFIG) for value in (original,raw))
        canonical=adapter.render(before,{'m_Text':after.units[0].source},CONFIG)
        if raw!=canonical:
            fail('variant','Unity UI replacement changed bytes outside m_Text')
    except FormatError as error:
        raise GameAssetError('variant','Native UI replacement differs from the exact selected literal') from error


def ui_objects(codec, stream, index, ids):
    if not index.state.records:
        fail('variant','UI native carrier has no serialized object records')
    try:
        files=externals(index)
    except (Refusal, UnicodeError) as error:
        raise GameAssetError('variant','UI script external table differs from verified shape') from error
    rows = []
    for m in index.members:
        if m.state.path_id not in ids:
            continue
        if m.state.class_id!=114 or not 256<=m.size<=MAX_OBJECT:
            fail('variant','Selected UI record differs from its native class or length bounds')
        offset=index.state.data_offset+m.state.relative_offset
        body=checked_object(codec.read(stream,offset,m.size),files)
        rows.append((m,offset,body.prefix))
    if len(rows)!=len(ids):
        fail('sources','A selected Silver Case UI component is missing')
    return rows


class UiPackageMixin:
    @classmethod
    def validate_config(cls, config):
        selected(config,cls.source_names,True)
        base={k:v for k,v in config.items() if k!='ui_members'}
        base['variant']=cls.base_variant
        super().validate_config(base)

    def inspect(self, sources, config, *, context):
        try:
            config=configuration(config)
            result=super().inspect(sources,config,context=context)
        except ValueError as error:
            raise GameAssetError('config','Silver Case UI package could not capture configuration') from error
        name=config['asset_file']
        extra=tuple(ArchiveMember(member.key,member.name,member.size,TextRecord(name,offset,prefix,b''))
                    for member,offset,prefix in ui_objects(self.serialized,sources[name],result.state.asset_index,
                                                         frozenset(config['ui_members'])))
        return ArchiveIndex(self.codec_id,result.members+extra,result.state)

    def validate_text_replacement(self, entry, original, raw):
        if len(entry.prefix)!=PREFIX_BYTES or entry.envelope:
            return super().validate_text_replacement(entry,original,raw)
        verify_replacement(original,raw)


class SilverCaseResourcesUiPackage(UiPackageMixin,SilverCaseResourcePackage):
    codec_id=ROOT_ID
    source_names=ROOT_FILES
    base_variant=EXTRA_VARIANT


class SilverCaseSceneUiPackage(UiPackageMixin,GrasshopperScenePackage):
    codec_id=SCENE_ID
    source_names=SCENE_FILES
    base_variant=SCENE_VARIANT


class SilverCaseUiArchive(GrasshopperSerialized):
    codec_id=STANDALONE_ID

    @staticmethod
    def validate_config(config):
        selected(config,STANDALONE_FILES,False)

    def inspect(self, source, config):
        config=configuration(config)
        ids=selected(config,STANDALONE_FILES,False)
        index=super().inspect(source,NATIVE)
        choices=ui_objects(self,source,index,ids)
        # The complete native Snapshot remains available to the existing
        # rebuild verifier; public exposure is restricted to proven fields.
        return ArchiveIndex(self.codec_id,tuple(m for m,_,_ in choices),index.state)

    def rebuild(self, source, index, replacements, output, config):
        try:
            config=configuration(config)
            replacements=mapping(replacements)
        except ValueError as error:
            raise GameAssetError('config','Silver Case UI rebuild inputs could not be captured') from error
        fresh=self.checked(source,index,config)
        capture={}
        for key,incoming in replacements.items():
            m=fresh.member(key)
            if _aliases(incoming,source) or _aliases(incoming,output):
                fail('stream','UI replacement must be a separate stream')
            size=_size(incoming)
            if not 256<=size<=MAX_OBJECT:
                fail('limit','UI target exceeds max native literal extent')
            original=self.read(source,fresh.state.data_offset+m.state.relative_offset,m.size)
            raw=self.read(incoming,0,size)
            if _size(incoming)!=size or self.read(incoming,0,size)!=raw:
                fail('conflict','UI replacement changed during capture')
            verify_replacement(original,raw)
            capture[key]=BytesIO(raw)
        return super().rebuild(source,index,capture,output,config)


CODEC_ID = 'vn_unity_container:silver-case-resource-ui-and-crunch'
ASSET = 'TheSilverCase_Data/resources.assets'
SIDECAR = ASSET + '.resS'
MEMBER = 'class-28/path-p633.crn'
PATH_ID = 633
SIZE_AT, STREAM_AT = 28, 80
STOCK_OFFSET, STOCK_BYTES = 1_192_555_668, 272_450
STOCK_SIDECAR_BYTES = 1_863_299_632
OBJECT_SHA = 'ea6d56c0c6d5b6a934af8e724e8605db5a59161f4a43ba94100d665aa2b9f781'
STOCK_CRN_SHA = '6902337f706a07abefbcef8326f5ec678b7d520ea0b83892210e861dcd8d4dbd'
CRUNCH_INFO = CrunchInfo(2048, 2048, 1, 29)
MAX_CRUNCH_BYTES = 8 * 1024**2


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


@dataclass(frozen=True)
class CrunchRecord:
    descriptor: bytes
    offset: int
    size: int


def record(body, sidecar_size):
    require(len(body) == 116, 'metadata', 'Silver Case Crunch descriptor length changed')
    size, = struct.unpack_from('<I', body, SIZE_AT)
    offset, payload_size = struct.unpack_from('<II', body, STREAM_AT)
    original = bytearray(body)
    struct.pack_into('<I', original, SIZE_AT, STOCK_BYTES)
    struct.pack_into('<II', original, STREAM_AT, STOCK_OFFSET, STOCK_BYTES)
    require(sha256(original).hexdigest() == OBJECT_SHA and size == payload_size
            and 64 <= size <= MAX_CRUNCH_BYTES and offset % 4 == 0 and offset + size <= sidecar_size
            and ((offset, size) == (STOCK_OFFSET, STOCK_BYTES) or offset >= STOCK_SIDECAR_BYTES),
            'metadata', 'Silver Case Crunch descriptor differs outside its verified streamed extent')
    return CrunchRecord(body, offset, size)


class SilverCaseResourcesCrunchPackage(SilverCaseResourcesUiPackage):
    codec_id = CODEC_ID

    def inspect(self, sources, config, *, context):
        index = super().inspect(sources, config, context=context)
        native = index.state.asset_index
        choices = [row for row in native.members if row.state.class_id == 28 and row.state.path_id == PATH_ID]
        require(len(choices) == 1 and not any(row.key == choices[0].key for row in index.members),
                'metadata', 'The exact Silver Case Crunch texture is absent or already projected')
        row, = choices
        offset = native.state.data_offset + row.state.relative_offset
        descriptor = self.serialized.read(sources[ASSET], offset, row.size)
        resource = sources[SIDECAR]
        texture = record(descriptor, _size(resource))
        stock = self.serialized.read(resource, STOCK_OFFSET, STOCK_BYTES)
        require(sha256(stock).hexdigest() == STOCK_CRN_SHA, 'sources', 'The original Silver Case Crunch stream changed')
        raw = stock if texture.offset == STOCK_OFFSET else self.serialized.read(resource, texture.offset, texture.size)
        require(inspect_crunch(raw) == CRUNCH_INFO, 'metadata', 'Silver Case Crunch stream header changed')
        entry = ArchiveMember(row.key, MEMBER, texture.size, texture)
        return ArchiveIndex(self.codec_id, index.members + (entry,), index.state)

    def project(self, sources, member, output):
        texture = member.state
        if type(texture) is not CrunchRecord:
            return super().project(sources, member, output)
        for block in self.serialized.blocks(sources[SIDECAR], texture.offset, texture.size):
            _write(output, block)

    def projected_sources(self, sources, native, member, raw):
        asset = native.state
        resource = sources[SIDECAR]
        length = _size(resource)
        offset = length + (-length % 4)
        target = bytearray(member.state.descriptor)
        struct.pack_into('<I', target, SIZE_AT, len(raw))
        struct.pack_into('<II', target, STREAM_AT, offset, len(raw))
        descriptor_padding = (-(asset.size - asset.data_offset)) % 8
        descriptor_offset = asset.size + descriptor_padding
        file_size = descriptor_offset + len(target)
        require(file_size <= self.max_source and offset + len(raw) <= self.max_source
                and file_size + offset + len(raw) <= self.max_group,
                'limit', 'Silver Case Crunch append exceeds the exact resource budget')
        header = bytearray(asset.prefix)
        selected = native.member(member.key)
        struct.pack_into('>I', header, 4, file_size)
        struct.pack_into('<I', header, selected.state.offset_field, descriptor_offset - asset.data_offset)
        asset_projection = Projection(((bytes(header), 0, len(header)),
                                      (sources[ASSET], asset.data_offset, asset.size - asset.data_offset),
                                      (bytes(descriptor_padding), 0, descriptor_padding),
                                      (bytes(target), 0, len(target))))
        resource_projection = Projection(((resource, 0, length), (bytes(offset - length), 0, offset - length),
                                          (raw, 0, len(raw))))
        return {ASSET:asset_projection, SIDECAR:resource_projection}

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            config = configuration(config)
            sources, outputs, replacements = mapping(sources, 2), mapping(outputs, 2), mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'Silver Case Crunch rebuild inputs could not be captured') from error
        members = [row for row in index.members if row.name == MEMBER]
        require(len(members) == 1, 'snapshot', 'Silver Case Crunch snapshot is missing its sole qualified texture')
        member, = members
        if member.key not in replacements:
            return super().rebuild(sources, index, replacements, outputs, config, context=context)
        fresh = self.checked(sources, index, config, context)
        member = fresh.member(member.key)
        incoming = replacements[member.key]
        require(not any(_aliases(output, source) for output in outputs.values() for source in sources.values())
                and not any(_aliases(incoming, stream) for stream in (*sources.values(), *outputs.values())),
                'stream', 'Silver Case Crunch needs independent input and output streams')
        length = _size(incoming)
        require(64 <= length <= MAX_CRUNCH_BYTES, 'limit', 'Silver Case Crunch exceeds its bounded stream size')
        raw = self.serialized.read(incoming, 0, length)
        require(_size(incoming) == length and self.serialized.read(incoming, 0, length) == raw,
                'conflict', 'Silver Case Crunch replacement changed during capture')
        require(inspect_crunch(raw) == CRUNCH_INFO, 'metadata', 'Silver Case Crunch changed geometry, format or userdata')
        before = self.serialized.read(sources[SIDECAR], member.state.offset, member.size)
        unchanged = {key:value for key,value in replacements.items() if key != member.key}
        if before == raw:
            return super().rebuild(sources, index, unchanged, outputs, config, context=context)
        projected = self.projected_sources(sources, fresh.state.asset_index, member, raw)
        intermediate = self.inspect(projected, config, context=context)
        out = super().rebuild(projected, intermediate, unchanged, outputs, config, context=context)
        self.checked(sources, fresh, config, context)
        return out
