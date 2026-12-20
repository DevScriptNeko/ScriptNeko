# SPDX-License-Identifier: GPL-3.0-only
"""Atomic Map table and native scene mirrors for one exact Windows edition."""

from collections import Counter
from contextlib import ExitStack
from io import BytesIO
import json
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from .archive import _size, _write
from .death_mark_ii import packed
from .freeze import configuration, mapping
from .map_base import MapFallbackPackage, State, encode, sha
from .oxenfree_dialogue import CONTROLS
from .oxenfree_large import SERIAL_CONFIG
from .oxenfree_localization import selected_literals
from .snapshot import same
from .oxenfree_map_fallback_pins import (ANCHORS, BASELINE_SHARED_LOOKUPS, FALLBACKS, KEYS, RESOURCE,
                                         RESOURCE_OBJECT, SOURCES, UNCHANGED_LOOKUPS)


ID = 'vn_oxenfree_map:coordinated-map'
CONFIG = {'variant':'oxenfree-unity6-coordinated-map-v1'}
DOC = 'map-text.json'
LIMIT = 32*1024
TEXT_LIMIT = 1024
TRIMMABLE = '\t\n\v\f\r \u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000'


def key_for(text):
    return sha(text.strip(TRIMMABLE).encode('utf-8'))


class MapDocument:
    api_version,version,format_id = 1,'1.0.0',ID

    @staticmethod
    def validate_config(config):
        if dict(configuration(config))!=CONFIG:
            raise FormatError('config','Select the exact coordinated Map edition.')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1<=len(raw)<=LIMIT:
            raise FormatError('limit','OXENFREE Map projection exceeds its bound.')
        try:
            rows = json.loads(raw)
        except ValueError as error:
            raise FormatError('encoding','OXENFREE Map projection requires valid JSON.') from error
        if (type(rows) is not list or len(rows)!=len(KEYS) or any(type(row) is not list or len(row)!=2
                or any(type(item) is not str for item in row) for row in rows) or tuple(row[0] for row in rows)!=KEYS):
            raise FormatError('identity','OXENFREE Map projection has unknown native keys.')
        reserved, fallbacks = {lookup for lookup,_ in UNCHANGED_LOOKUPS},set()
        for key,text in rows:
            try:
                value = key_for(text)
                if not text.strip(TRIMMABLE) or '\x00' in text or len(text.encode('utf-8'))>TEXT_LIMIT:
                    raise FormatError('limit','Keep the reviewed native Map text bounds.',key)
            except UnicodeError as error:
                raise FormatError('encoding','Map labels must be valid UTF-8.',key) from error
            if key in ANCHORS:
                if value in reserved and (key,value) not in BASELINE_SHARED_LOOKUPS:
                    raise FormatError('lookup','Two English Map entries must retain distinct lookups.',key)
                reserved.add(value)
            else:
                fallbacks.add(value)
        if reserved&fallbacks:
            raise FormatError('lookup','A Map fallback would start resolving as a table lookup.')
        return Document(ID,raw,tuple(Unit(key,text,order=order) for order,(key,text) in enumerate(rows)),None)

    def render(self,document,translations,config):
        if type(document) is not Document:
            raise FormatError('snapshot','An original OXENFREE Map document is required.')
        original = self.parse(document.raw,config)
        edits = mapping(translations,len(KEYS))
        if not same(original,document) or set(edits)-set(KEYS):
            raise FormatError('snapshot','Unexpected OXENFREE Map projection change.')
        updated = []
        for unit in original.units:
            new = edits.get(unit.key,unit.source)
            if type(new) is not str or CONTROLS.findall(new)!=CONTROLS.findall(unit.source):
                raise FormatError('controls','Preserve the authored Map controls.',unit.key)
            updated.append((unit.key,new))
        raw = encode(updated)
        self.parse(raw,config)
        return raw


class MapPackage(MapFallbackPackage):
    codec_id = ID

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.format = MapDocument()

    def validate_config(self,config):
        if dict(configuration(config))!=CONFIG:
            raise GameAssetError('config','Select the exact coordinated Map edition.')

    def resource(self,stream):
        index = self.serialized.inspect(stream,SERIAL_CONFIG)
        member, = (m for m in index.members if m.state.path_id==RESOURCE_OBJECT and m.state.class_id==114)
        raw = self.serialized.read(stream,index.state.data_offset+member.state.relative_offset,member.size)
        rows = selected_literals(raw,10,omit_anchors=False)
        value = {row.key:row.text for row in rows if row.key in ANCHORS}
        other = Counter(key_for(row.text) for row in rows if row.key not in ANCHORS)
        if len(rows)!=30 or set(value)!=set(ANCHORS) or tuple(sorted(other.items()))!=UNCHANGED_LOOKUPS:
            raise GameAssetError('identity','The Map table or its unchanged lookups differ from the approved edition.')
        return index,member,raw,rows,value

    def scene_rows(self,primary,descriptor):
        # A map table row can appear on multiple Text components in one scene.
        # Keep each native path distinct as it passes through the base validator.
        sites = descriptor['sites']
        key_by_path = {str(site['text']):site['key'] for site in sites}
        indexed = descriptor | {'sites':[site | {'key':str(site['text'])} for site in sites]}
        index,rows = self.rows(primary,indexed)
        if len(rows)!=len(sites):
            raise GameAssetError('identity','A Map scene lost a reviewed native Text object.')
        return index,tuple((key_by_path[path],*native) for path,native in rows.items())

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        if set(sources)!={RESOURCE,*SOURCES}:
            raise GameAssetError('sources','Select the pinned table and all loose and bundled Map partners.')
        _,_,table,_,values = self.resource(sources[RESOURCE])
        pins = [(RESOURCE,sha(table))]
        seen = Counter()
        for name,descriptor in SOURCES.items():
            with ExitStack() as stack:
                primary,_,_ = self.native(stack,sources[name],descriptor)
                _,rows = self.scene_rows(primary,descriptor)
                for key,_,body,text in rows:
                    expected = values.setdefault(key,text)
                    if key_for(expected)!=key_for(text) or (key in FALLBACKS and expected!=text):
                        raise GameAssetError('conflict','Loose, bundled or table Map partners disagree.')
                    seen[key] += 1
                    pins.append((name,key,sha(body)))
        if set(values)!=set(KEYS) or sum(seen.values())!=152 or any(seen[key]!=2 for key in FALLBACKS):
            raise GameAssetError('identity','A reviewed Map partner is missing.')
        raw = encode([(key,values[key]) for key in KEYS])
        self.format.parse(raw,CONFIG)
        return ArchiveIndex(ID,(ArchiveMember(DOC,DOC,len(raw)),),State(raw,tuple(pins)))

    def read_member(self,sources,index,key,output,config,*,context):
        if key!=DOC or not same(index,self.inspect(sources,config,context=context)):
            raise GameAssetError('snapshot','Unexpected OXENFREE Map projection.')
        _write(output,index.state.document)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh = self.inspect(sources,config,context=context)
        if not same(index,fresh) or set(outputs)!=set(sources) or set(replacements)-{DOC}:
            raise GameAssetError('snapshot','Unexpected OXENFREE Map projection.')
        desired = fresh.state.document
        changes = {}
        if DOC in replacements:
            data = replacements[DOC]
            if not 1<=_size(data)<=LIMIT:
                raise GameAssetError('limit','OXENFREE Map projection exceeds its bound.')
            desired = self.serialized.read(data,0,_size(data))
            before, after = (self.format.parse(body,CONFIG) for body in (fresh.state.document,desired))
            changes = {right.key:right.source for left,right in zip(before.units,after.units,strict=True)
                       if left.source!=right.source}
            if self.format.render(before,changes,CONFIG)!=desired:
                raise GameAssetError('metadata','The OXENFREE Map projection was edited outside its text fields.')
        with ExitStack() as staged:
            results = dict(sources)
            if any(key in ANCHORS for key in changes):
                raw = sources[RESOURCE]
                index,member,table,rows,_ = self.resource(raw)
                chunks,cursor = [],0
                for row in rows:
                    if row.key in changes:
                        chunks.extend((table[cursor:row.start],packed(changes[row.key])))
                        cursor = row.end
                new_table = b''.join((*chunks,table[cursor:]))
                output = staged.enter_context(TemporaryFile('w+b'))
                self.serialized.rebuild(raw,index,{member.key:BytesIO(new_table)},output,SERIAL_CONFIG)
                results[RESOURCE] = output
            for name,descriptor in SOURCES.items():
                if not any(site['key'] in changes for site in descriptor['sites']):
                    continue
                original = sources[name]
                with ExitStack() as decode:
                    primary,bundle,outer = self.native(decode,original,descriptor)
                    metadata,rows = self.scene_rows(primary,descriptor)
                    edits = {member:BytesIO(body[:144]+packed(changes[key])) for key,member,body,_ in rows
                             if key in changes}
                    changed = staged.enter_context(TemporaryFile('w+b'))
                    self.serialized.rebuild(primary,metadata,edits,changed,SERIAL_CONFIG)
                    results[name] = bundle.append(original,outer,changed) if bundle is not None else changed
            if changes and self.inspect(results,config,context=context).state.document!=desired:
                raise GameAssetError('metadata','OXENFREE Map partners failed the coupled reread.')
            for name,stream in results.items():
                for chunk in self.serialized.blocks(stream,0,_size(stream)):
                    _write(outputs[name],chunk)
