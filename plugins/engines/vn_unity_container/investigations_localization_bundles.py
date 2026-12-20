# SPDX-License-Identifier: GPL-3.0-only
"""Exact Collection localization banks with checked shared IDs and Addressables."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from struct import pack

from scriptneko.sdk import ArchiveIndex, GameAssetError
from .extended_bundle import VARIANT as STORAGE
from .investigations_message_bundle import InvestigationsMessageBundle, MessageSnapshot
from .investigations_rgba_image import UNITY
from .investigations_storage import InvestigationsStorage
from .letter_xml_archive import CabSidecarArchive
from .serialized import Reader

from .investigations_localization_strings import CONFIG as TEXT, FONT_TABLE, StringTableText, object_table

ID = 'vn_unity_container:investigations-en-localization-bundles'
VARIANT = 'investigations-unity2022-en-localization-catalogue-v1'
CONFIG = {'variant': VARIANT}
SCOPE_SHA256 = '9df4e18e9a45b22f69c0b66f2755ee2bd8c8da1ad301bfc37da609e35c739809'


def fail(error, message):
    raise GameAssetError(error, message)


def external_names(state):
    reader = Reader(state.metadata,state.header_size)
    reader.zero_string()
    reader.number('i')
    has_trees = reader.boolean()
    for _ in range(reader.count()):
        class_id = reader.number('i')
        reader.boolean()
        reader.number('h')
        if class_id == 114:
            reader.take(16)
        reader.take(16)
        if has_trees:
            nodes, names = reader.count(), reader.count()
            reader.take(32*nodes+names)
            reader.take(4*reader.count())
    for _ in range(reader.count()):
        reader.align()
        reader.take(24)
    for _ in range(reader.count()):
        reader.take(4)
        reader.align()
        reader.take(8)
    results = []
    for _ in range(reader.count(128)):
        reader.zero_string()
        reader.take(20)
        results.append(reader.zero_string().decode('utf8','strict').rsplit('/',1)[-1])
    return tuple(results)


def key_hash(keys):
    return sha256(b''.join(pack('<q', key) for key in keys)).hexdigest()


class LocalizationArchive(CabSidecarArchive):
    unity_version = UNITY
    codec_id = 'vn_unity_container:investigations-localization-private-archive'
    variant = 'investigations-unity2022-localization-leaf-v1'

    @staticmethod
    def accepts(member):
        return member.state.class_id == 114


class LocalizationBundle(InvestigationsMessageBundle):
    codec_id = 'vn_unity_container:investigations-localization-private-bundle'

    def __init__(self,tables,cancellation=None):
        self.game = 'localization-en'
        self.variant = 'investigations-unity2022-en-pinned-stringtable-bundle-v1'
        self.tables = tables
        self.legacy = LocalizationArchive(cancellation)
        self.bundle = InvestigationsStorage(cancellation)
        self.format = StringTableText()
        self.text_config = TEXT

    def inspect(self,source,config):
        self.validate_config(config)
        outer = self.bundle.inspect(source,{'variant':STORAGE})
        raw = self.legacy._capture(source)
        if (len(raw),sha256(raw).digest()) != (outer.state.size,outer.state.source_sha256):
            fail('conflict','Native localization bundle changed during capture')
        index, stream, _, _ = self.legacy._open(raw)
        native = index.state.inner_index
        externals = external_names(native.state)
        members, seen = [],set()
        for member in index.members:
            record = native.member(member.key).state
            body = self.legacy.inner.read(stream,native.state.data_offset+record.relative_offset,record.size)
            projected = object_table(body)
            expected = self.tables.get(projected.name)
            if (expected is None or projected.name in seen or len(externals)!=1 or record.path_id!=expected['object_path']
                    or (externals[projected.file_id-1],projected.shared_path_id)!=tuple(expected['shared_pointer'])
                    or body[:28].hex()!=expected['object_prefix']
                    or key_hash([row.key for row in projected.rows])!=expected['ordered_row_ids_sha256']):
                fail('metadata','Native English localization object or its shared pointer changed')
            seen.add(projected.name)
            if projected.name != FONT_TABLE:
                members.append(replace(member,name=projected.name+'.localized'))
        if set(self.tables)!=seen:
            fail('metadata','Exact approved English localization table roster required')
        if self._digest(source)!=(outer.state.size,outer.state.source_sha256):
            fail('conflict','Native localization bundle changed after inspection')
        return ArchiveIndex(self.codec_id,tuple(members),MessageSnapshot(outer,index,self.game))


def facts():
    path = Path(__file__).with_name('investigations_localization_strings_scope.json')
    with path.open('rb') as stream:
        raw = stream.read(65537).replace(b'\r\n',b'\n')
    if len(raw)>65536 or sha256(raw).hexdigest()!=SCOPE_SHA256:
        fail('config','Exact reviewed English localization scope metadata changed')
    return json.loads(raw)
