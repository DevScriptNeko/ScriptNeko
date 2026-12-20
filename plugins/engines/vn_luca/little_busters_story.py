# SPDX-License-Identifier: GPL-3.0-only
"""Canonical native carrier for the exact clear Steam Little Busters story."""
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO

from .archive import LucaPakCodec, VARIANT, _aliases, _empty_output, _fail, _length, _write
from .cz import CzImageCodec
from .loopers_dialogue import U32, records
from .loopers_story import bookmarks
from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .little_busters_native import (CONFIG as FORMAT, SCENE, LittleBustersEnglish, external_reference, relocate_label)

ID = 'vn_luca:little-busters-clear-english-story'
CONFIG = {'variant': 'little-busters-clear-english-script-v1'}
PAK = {'variant': VARIANT, 'name_encoding': 'utf-8'}
SOURCE = 'files/SCRIPT.PAK'
OPAQUE = {'SEEN8500', 'SEEN8501'}
MAX_SOURCE = 64 * 1024**2


def rewrite_calls(raw, rows, addresses):
    result = None
    for row in rows:
        ref = external_reference(raw,row)
        if ref is None or ref[1] is None:
            continue
        name,position,old=ref
        new=addresses[name][old]
        if old!=new:
            if result is None:
                result=bytearray(raw)
            U32.pack_into(result,position,new)
    return bytes(result) if result is not None else raw


class LittleBustersStory:
    api_version = 2
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def __init__(self):
        self.transport = LucaPakCodec()
        self.format = LittleBustersEnglish()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            _fail('config', 'Select the exact Little Busters clear SCRIPT variant')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            _fail('context', 'Little Busters story uses the English source slot')

    def read(self, source, member):
        return self.transport._read(source, member.state.offset, member.size)

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or set(sources) != {SOURCE} or _length(sources[SOURCE]) > MAX_SOURCE:
            _fail('sources', 'Little Busters requires its bounded original SCRIPT.PAK')
        source = sources[SOURCE]
        archive = self.transport.inspect(source, PAK)
        if len(archive.members) != 169:
            _fail('variant', 'Little Busters requires the exact original archive layout')
        members = {m.key:m for m in archive.members
                   if (SCENE.fullmatch(m.name) and m.name not in OPAQUE) or m.name == '_SAYAVOICE'}
        labels = next((m for m in archive.members if m.name == '_SCR_LABEL'), None)
        if len(members) != 157 or labels is None:
            _fail('variant', 'Little Busters story or bookmark membership differs')
        table = bookmarks(self.read(source,labels))
        if len(table) != 159 or table[-1] or any(table[i] for i in (122,123)):
            _fail('branch', 'Little Busters bookmark table count or excluded rows differ')
        scripts = {}
        targets = {}
        try:
            for member in members.values():
                name = member.name.lower()
                raw = self.read(source,member)
                rows = records(raw)
                scripts[name] = raw, rows
                starts = {r.offset for r in rows}
                targets[name] = starts
                if name != '_sayavoice':
                    relocate_label(table[member.state.native_id-1],{at:at for at in starts})
                elif len(rows)!=361 or any(row.opcode!=105 for row in rows):
                    _fail('variant', 'Little Busters standalone voice captions changed native framing')
            for raw, rows in scripts.values():
                for row in rows:
                    ref = external_reference(raw,row)
                    if ref is not None and ref[2] not in targets.get(ref[0],()):
                        _fail('branch', 'Little Busters cross-scene target is absent')
        except (FormatError,IndexError) as error:
            raise GameAssetError('variant', 'Little Busters direct link or bookmarks cannot be verified') from error
        public = tuple(ArchiveMember(m.key,m.name,m.size) for m in members.values())
        pin = sha256(self.transport._read(source,0,_length(source))).digest()
        return ArchiveIndex(ID,public,pin), archive, members, labels, table, scripts

    def inspect(self,sources,config,*,context):
        return self.snapshot(sources,config,context)[0]

    def checked(self,sources,index,config,context):
        fresh, archive, members, labels, table, scripts = self.snapshot(sources,config,context)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            _fail('conflict', 'Little Busters source or original document index changed')
        return archive,members,labels,table,scripts

    def read_members(self,sources,index,keys,open_output,config,*,context):
        _,members,_,_,scripts = self.checked(sources,index,config,context)
        if type(keys) is not tuple or len(keys)>len(members) or len(set(keys))!=len(keys) or set(keys)-members.keys():
            _fail('member', 'Select known distinct Little Busters story members')
        to_order={name:{row.offset:i for i,row in enumerate(rows)}for name,(_,rows)in scripts.items()}
        for key in keys:
            with open_output(key) as out:
                _empty_output(sources[SOURCE],out)
                raw,rows=scripts[members[key].name.lower()]
                _write(out,rewrite_calls(raw,rows,to_order))

    def read_member(self,sources,index,key,output,config,*,context):
        @contextmanager
        def target(_):
            yield output
        self.read_members(sources,index,(key,),target,config,context=context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        archive,members,labels,table,scripts = self.checked(sources,index,config,context)
        if not isinstance(replacements,Mapping) or set(replacements)-members.keys() or set(outputs)!={SOURCE}:
            _fail('contract', 'Little Busters replacement requires selected story documents and one native output')
        source,output = sources[SOURCE],outputs[SOURCE]
        table = list(table)
        edits = {}
        shifts = {}
        to_order={name:{row.offset:i for i,row in enumerate(rows)}for name,(_,rows)in scripts.items()}
        to_offset={name:{index:offset for offset,index in mapping.items()}for name,mapping in to_order.items()}
        try:
            for key,stream in replacements.items():
                if _aliases(source,stream) or _aliases(output,stream) or not 4 <= _length(stream) <= MAX_SOURCE:
                    _fail('contract','Little Busters replacement stream is not independent or exceeds budget')
                member = members[key]
                name = member.name.lower()
                original, old_rows = scripts[name]
                changed = self.transport._read(stream,0,_length(stream))
                before = self.format.parse(rewrite_calls(original,old_rows,to_order),FORMAT)
                after = self.format.parse(changed,FORMAT)
                change = {left.key:right.source for left,right in zip(before.units,after.units,strict=True) if left.source!=right.source}
                if self.format.render(before,change,FORMAT) != changed:
                    _fail('variant','Little Busters edit changes bytes outside native text')
                changed=rewrite_calls(changed,after.state[0],to_offset)
                if changed != original:
                    mapping = {a.offset:b.offset for a,b in zip(old_rows,after.state[0],strict=True)}
                    shifts[name] = mapping
                    if name != '_sayavoice':
                        i = member.state.native_id-1
                        table[i] = relocate_label(table[i],mapping)
                    edits[key] = changed
            if shifts:
                for member in members.values():
                    name = member.name.lower()
                    original, old_rows = scripts[name]
                    changed = bytearray(edits.get(member.key,original))
                    patch = False
                    for row in old_rows:
                        ref = external_reference(original,row)
                        if ref is None or ref[1] is None or ref[0] not in shifts:
                            continue
                        target,to,offset = ref
                        shifted = shifts[target][offset]
                        if shifted != offset:
                            at = shifts[name][row.offset] if name in shifts else row.offset
                            U32.pack_into(changed,at+to-row.offset,shifted)
                            patch = True
                    if patch:
                        edits[member.key] = bytes(changed)
        except (FormatError,ValueError,KeyError) as error:
            raise GameAssetError('variant', 'Little Busters canonical native edit validation failed') from error
        if table != bookmarks(self.read(source,labels)):
            data = b'\r\n'.join(table)
            edits[labels.key] = b'LZW\0' + U32.pack(len(data)) + CzImageCodec()._pack(data)
        self.transport.rebuild(source,archive,{key:BytesIO(body) for key,body in edits.items()},output,PAK)
