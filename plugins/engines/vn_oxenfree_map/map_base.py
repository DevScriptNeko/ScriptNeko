# SPDX-License-Identifier: GPL-3.0-only
"""Atomic projection of the three reviewed stock map fallbacks and their aliases."""

from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from struct import unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext, Unit

from .archive import _size, _write
from .bundle_textures import NodeStream
from .death_mark_ii import packed, string
from .freeze import configuration, mapping
from .oxenfree_choice_family import FamilyBundle
from .oxenfree_dialogue import CONTROLS
from .oxenfree_large import Reader, SERIAL_CONFIG
from .serialized import SerializedArchiveCodec
from .snapshot import same


ID = 'vn_unity_container:oxenfree-map-fallback-pairs'
CONFIG = {'variant':'oxenfree-unity6-english-map-fallback-pairs-v1'}
DOC = 'map-fallbacks.json'
LIMIT = 8192
KEYS = ('level19:1196','level19:1198','level25:2704')
MAP_AUTO = packed('')+packed('')+packed('Map')+bytes.fromhex('010000000100000001000000')


def sha(raw):
    return sha256(raw).hexdigest()


def encode(rows):
    return json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode('utf-8')


class MapFallbackDocument:
    api_version,version,format_id = 1,'1.0.0',ID

    @staticmethod
    def validate_config(config):
        value = configuration(config)
        hashes = value.get('english_lookup_sha256')
        if (set(value)!={'variant','english_lookup_sha256'} or value['variant']!=CONFIG['variant']
                or not isinstance(hashes,tuple) or len(hashes)!=29
                or any(type(pin) is not str or len(pin)!=64 or any(ch not in '0123456789abcdef' for ch in pin)
                       for pin in hashes) or len(set(hashes))!=29):
            raise FormatError('config','Expected the exact English stock Map lookup pins.')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1<=len(raw)<=LIMIT:
            raise FormatError('limit','OXENFREE fallback projection exceeds its bound.')
        try:
            rows = json.loads(raw)
        except ValueError as error:
            raise FormatError('encoding','OXENFREE fallback projection requires valid JSON.') from error
        if (type(rows) is not list or len(rows)!=3 or any(type(row) is not list or len(row)!=2
                or any(type(item) is not str for item in row) for row in rows) or tuple(row[0] for row in rows)!=KEYS):
            raise FormatError('identity','OXENFREE fallback projection has unknown native keys.')
        for key,text in rows:
            if not text.strip() or '\0' in text or len(text.encode())>1024:
                raise FormatError('limit','OXENFREE fallback edit exceeds its field bound.',key)
            if sha(text.strip().encode()) in config['english_lookup_sha256']:
                raise FormatError('lookup','The replacement would change the native fallback into a table lookup.',key)
        return Document(ID,raw,tuple(Unit(key,text,order=order) for order,(key,text) in enumerate(rows)),None)

    def render(self,document,translations,config):
        if type(document) is not Document:
            raise FormatError('snapshot','An original OXENFREE fallback document is required.')
        original = self.parse(document.raw,config)
        edits = mapping(translations,3)
        if not same(original,document) or set(edits)-set(KEYS):
            raise FormatError('snapshot','Unexpected OXENFREE fallback projection change.')
        updated = []
        for unit in original.units:
            new = edits.get(unit.key,unit.source)
            if type(new) is not str or CONTROLS.findall(new)!=CONTROLS.findall(unit.source):
                raise FormatError('controls','Preserve the authored fallback controls.',unit.key)
            updated.append((unit.key,new))
        raw = encode(updated)
        self.parse(raw,config)
        return raw


@dataclass(frozen=True)
class State:
    document: bytes
    bodies: tuple


class MapFallbackPackage:
    api_version,version,codec_id,can_write = 2,'1.0.0',ID,True

    def __init__(self,cancellation=None):
        self.cancellation = cancellation
        self.serialized = SerializedArchiveCodec(cancellation)
        self.format = MapFallbackDocument()

    def validate_config(self,config):
        if dict(configuration(config))!=CONFIG:
            raise GameAssetError('config','Select the exact pinned OXENFREE map fallbacks.')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!='en':
            raise GameAssetError('context','Select the English source locale for these shared fallbacks.')

    def native(self,stack,stream,descriptor):
        if 'node' not in descriptor:
            return stream,None,None
        bundle = FamilyBundle(descriptor['node'],descriptor['structure'],self.cancellation)
        outer = bundle.inspect(stream)
        data = stack.enter_context(bundle.decoded(stream,outer))
        reader = Reader(data,bundle)
        primary = NodeStream(reader,bundle.scene_node(outer.state))
        companion, = (node for node in outer.state.nodes if node.name==bundle.scene+b'.sharedAssets')
        pointer_src = NodeStream(reader,companion)
        pointer_map = self.serialized.inspect(pointer_src,SERIAL_CONFIG)
        observed = {entry.state.path_id:sha(self.serialized.read(pointer_src,pointer_map.state.data_offset+
                    entry.state.relative_offset,entry.size)) for entry in pointer_map.members
                    if entry.state.class_id==115 and str(entry.state.path_id) in descriptor['scripts']}
        if {str(key):value for key,value in observed.items()}!=descriptor['scripts']:
            raise GameAssetError('variant','The reviewed bundled LocalizedLabel or UGUI Text script changed.')
        return primary,bundle,outer

    def rows(self,stream,descriptor):
        index = self.serialized.inspect(stream,SERIAL_CONFIG)
        objects = {row.state.path_id:row for row in index.members}
        values = {}
        for spec in descriptor['sites']:
            text = objects[spec['text']]
            label = objects[spec['label']]
            owner = objects[spec['owner']]
            value = self.serialized.read(stream,index.state.data_offset+text.state.relative_offset,text.size)
            sibling = self.serialized.read(stream,index.state.data_offset+label.state.relative_offset,label.size)
            native_owner = self.serialized.read(stream,index.state.data_offset+owner.state.relative_offset,owner.size)
            if (text.state.class_id!=114 or label.state.class_id!=114 or owner.state.class_id!=1 or native_owner[-1]!=1
                    or sha(value[:144])!=spec['text_prefix_sha256'] or sha(sibling)!=spec['label_sha256']
                    or sibling[28:]!=MAP_AUTO or unpack_from('<iq',value,0)!=(0,spec['owner'])):
                raise GameAssetError('variant','The exact enabled OXENFREE fallback components or owner changed.')
            original,end = string(value,144,1024)
            if end!=len(value):
                raise GameAssetError('variant','Unexpected tail after the reviewed UGUI Text field.')
            values[spec['key']] = (text.key,value,original)
        return index,values

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        if set(sources)!=set(SOURCES):
            raise GameAssetError('sources','Loose and bundled scene sources must be selected together.')
        values,pins = {},[]
        for name,descriptor in SOURCES.items():
            with ExitStack() as stack:
                primary,_,_ = self.native(stack,sources[name],descriptor)
                _,rows = self.rows(primary,descriptor)
                for key,(_,body,text) in rows.items():
                    if values.setdefault(key,text)!=text:
                        raise GameAssetError('conflict','Loose and bundled stock fallbacks disagree.')
                    pins.append((name,key,sha(body)))
        raw = encode([(key,values[key]) for key in KEYS])
        self.format.parse(raw,FORMAT_CONFIG)
        return ArchiveIndex(ID,(ArchiveMember(DOC,DOC,len(raw)),),State(raw,tuple(pins)))

    def read_member(self,sources,index,key,output,config,*,context):
        if key!=DOC or not same(index,self.inspect(sources,config,context=context)):
            raise GameAssetError('snapshot','Unexpected OXENFREE map fallback projection.')
        _write(output,index.state.document)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh = self.inspect(sources,config,context=context)
        if not same(index,fresh) or set(outputs)!=set(sources) or set(replacements)-{DOC}:
            raise GameAssetError('snapshot','Unexpected OXENFREE map fallback projection.')
        desired = fresh.state.document
        changes = {}
        if DOC in replacements:
            data = replacements[DOC]
            if not 1<=_size(data)<=LIMIT:
                raise GameAssetError('limit','OXENFREE fallback projection exceeds its bound.')
            desired = self.serialized.read(data,0,_size(data))
            before, after = (self.format.parse(body,FORMAT_CONFIG) for body in (fresh.state.document,desired))
            changes = {right.key:right.source for left,right in zip(before.units,after.units,strict=True)
                       if left.source!=right.source}
            if self.format.render(before,changes,FORMAT_CONFIG)!=desired:
                raise GameAssetError('metadata','The OXENFREE fallback projection was edited outside its text fields.')
        with ExitStack() as staged:
            results = {}
            for name,descriptor in SOURCES.items():
                original = sources[name]
                results[name] = original
                if not any(site['key'] in changes for site in descriptor['sites']):
                    continue
                with ExitStack() as decode:
                    primary,bundle,outer = self.native(decode,original,descriptor)
                    metadata,rows = self.rows(primary,descriptor)
                    edits = {member:BytesIO(body[:144]+packed(changes[key])) for key,(member,body,_) in rows.items()
                             if key in changes}
                    changed = staged.enter_context(TemporaryFile('w+b'))
                    self.serialized.rebuild(primary,metadata,edits,changed,SERIAL_CONFIG)
                    if bundle is not None:
                        changed = bundle.append(original,outer,changed)
                    results[name] = changed
            if self.inspect(results,config,context=context).state.document!=desired:
                raise GameAssetError('metadata','Loose and bundled OXENFREE fallbacks failed the coupled reread.')
            for name,stream in results.items():
                for chunk in self.serialized.blocks(stream,0,_size(stream)):
                    _write(outputs[name],chunk)


from .oxenfree_map_fallback_pins import FORMAT_CONFIG, SOURCES
