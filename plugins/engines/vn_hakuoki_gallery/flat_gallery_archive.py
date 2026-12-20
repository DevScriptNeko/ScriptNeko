"""Private fixed-extent TID gallery over native compact PAC and nested CL3.

SPDX-License-Identifier: GPL-3.0-only
No CPK is synthesized: recipes must retain the qualified exact CPK input.
"""
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from pathlib import PurePosixPath
import re
import struct

from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,check_cancellation as check
from plugins.vn_dwpack.archive import directory,alias,size
from .cl3_facts import walk_offsets,parse,MAX_DEPTH
from .compact_dwpack import captured_member,rebuild as compact,read_exact,write,MAX_NATIVE_OUTPUT
from .directory_mirror import DirectoryMirror

ID='vn_hakuoki_gallery:archive'
VARIANT='hakuoki-contiguous-PAC-fixed-TID-CL3-gallery-v1'
CHUNK=4*1024**2


def fail(message):
    raise GameAssetError('hakuoki-gallery',message)


def digest(source):
    source.seek(0)
    value=sha256()
    while True:
        body=source.read(CHUNK)
        check()
        if type(body) is not bytes:
            fail('Source SHA capture requires byte chunks')
        if not body:
            break
        value.update(body)
    return value.hexdigest()


def portable(value):
    name=PurePosixPath(value).name
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]','_',name).rstrip(' .')[:80]
    return name or 'native.tid'


def check_CL3_metadata_spans(raw,depth=0):
    """No image span may alias a native header, index, link or other section."""
    if depth>MAX_DEPTH:
        fail('Native CL3 exceeds the scoped nesting bound')
    sections,files=parse(raw)
    order='<' if raw[3]==ord('L') else '>'
    count,section_at=struct.unpack_from(order+'II',raw,12)
    amount,_,collection_at=sections['FILE_COLLECTION']
    protected=[(0,24),(section_at,section_at+count*0x50),
               (collection_at,collection_at+amount*0x230)]
    protected.extend((offset,offset+size) for name,(_,size,offset) in sections.items()
                     if name!='FILE_COLLECTION')
    spans=sorted((f.offset,f.offset+f.size) for f in files)
    if any(a[1]>b[0] for a,b in zip(spans,spans[1:])):
        fail('Native CL3 children overlap or alias')
    for file in files:
        start,end=file.offset,file.offset+file.size
        if any(start<b and a<end for a,b in protected):
            fail('Native CL3 payload overlaps protected metadata')
        payload=memoryview(raw)[start:end]
        if payload[:3]==b'CL3':
            check_CL3_metadata_spans(payload,depth+1)


class FlatGalleryArchive:
    api_version=1
    batch_read_api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            fail('Select the explicit contiguous fixed-extent TID gallery variant')

    def inspect(self,source,config):
        self.validate_config(config)
        witness=digest(source)
        slots,base,state=directory(source)
        if not 1<=len(slots)<=8192 or state[0]>MAX_NATIVE_OUTPUT:
            fail('Native source exceeds the qualified compact directory/seek bound')
        cursor=base
        members=[]
        for ordinal,slot in enumerate(slots):
            check()
            if slot.offset!=cursor or slot.compressed!=1:
                fail('Native source has opaque gaps, reordered payloads or uncompressed members')
            cursor+=slot.stored
            suffix=PurePosixPath(slot.name).suffix.lower()
            if suffix not in ('.tid','.png','.cl3'):
                continue
            raw=captured_member(source,slot)
            if suffix=='.cl3':
                check_CL3_metadata_spans(raw)
                leaves=list(walk_offsets(raw))
                intervals=sorted((o,o+n) for _,o,n,_ in leaves)
                if any(a[1]>b[0] for a,b in zip(intervals,intervals[1:])):
                    fail('Nested CL3 leaf extents overlap or alias')
            else:
                leaves=[(slot.name,0,len(raw),0)]
            for leafordinal,(name,offset,amount,depth) in enumerate(leaves):
                ext=PurePosixPath(name).suffix.lower()
                if ext not in ('.tid','.png'):
                    continue
                if suffix=='.cl3' and ext!='.tid':
                    fail('Variable-size nested PNG is outside the fixed-native-TID scope')
                expected=b'TID' if ext=='.tid' else b'\x89PNG\r\n\x1a\n'
                if raw[offset:offset+len(expected)]!=expected:
                    fail('Native image suffix and magic differ')
                key=f'outer-{ordinal:05d}-leaf-{leafordinal:05d}'
                display=f'gallery/{ordinal:05d}/{leafordinal:05d}-{portable(name)}'
                members.append(ArchiveMember(key,display,amount,
                    (ordinal,leafordinal,offset,amount,slot.name,name)))
        if cursor!=state[0] or digest(source)!=witness:
            fail('Opaque source tail or source mutation during index capture')
        return ArchiveIndex(ID,tuple(members),(state[0],witness,state[1]))

    def checked(self,source,index,config):
        fresh=self.inspect(source,config)
        if (type(index) is not ArchiveIndex or fresh!=index or fresh.state!=index.state
                or tuple(m.state for m in fresh.members)!=tuple(m.state for m in index.members)):
            fail('Gallery source, logical index or native leaf metadata changed')
        return fresh

    def read_member(self,source,index,key,output,config):
        @contextmanager
        def target(_):
            yield output
        self.read_members(source,index,(key,),target,config)

    def read_members(self,source,index,keys,open_output,config):
        index=self.checked(source,index,config)
        lookup={m.key:m for m in index.members}
        if (type(keys) is not tuple or len(set(keys))!=len(keys)
                or any(type(k) is not str or k not in lookup for k in keys)):
            fail('Requested native leaf keys must be unique inspected identities')
        slots,base,_=directory(source)
        previous,raw=None,None
        for key in keys:
            check()
            ordinal,_,offset,amount,_,_=lookup[key].state
            if ordinal!=previous:
                raw=captured_member(source,slots[ordinal])
                previous=ordinal
            with open_output(key) as output:
                if alias(source,output) or size(output):
                    fail('Gallery target must be empty and distinct from source')
                for start in range(0,amount,CHUNK):
                    check()
                    write(output,raw[offset+start:offset+min(amount,start+CHUNK)])
        if digest(source)!=index.state[1]:
            fail('Native source changed while reading gallery leaves')

    def rebuild(self,source,index,replacements,output,config):
        index=self.checked(source,index,config)
        lookup={m.key:m for m in index.members}
        if (not isinstance(replacements,Mapping) or alias(source,output) or size(output)
                or any(type(k) is not str or k not in lookup for k in replacements)):
            fail('Expected inspected leaf replacements and empty distinct native output')
        selected={}
        for key,stream in replacements.items():
            if alias(stream,source) or alias(stream,output):
                fail('Native replacement streams must be distinct')
            selected.setdefault(lookup[key].state[0],[]).append((lookup[key],stream))
        slots,base,_=directory(source)
        position={s.name:i for i,s in enumerate(slots)}

        def transform(slot,capture):
            edits=selected.get(position[slot.name])
            if not edits:
                return None
            original=capture()
            changed=bytearray(original)
            nested=PurePosixPath(slot.name).suffix.lower()=='.cl3'
            for member,stream in edits:
                check()
                _,_,offset,amount,_,_=member.state
                stream.seek(0)
                if not nested and PurePosixPath(slot.name).suffix.lower()=='.png':
                    replacement=bytearray()
                    while True:
                        part=stream.read(CHUNK)
                        check()
                        if type(part) is not bytes or len(replacement)+len(part)>64*1024**2:
                            fail('Direct native PNG exceeds bounded member size')
                        if not part:
                            break
                        replacement.extend(part)
                    if not replacement.startswith(b'\x89PNG\r\n\x1a\n'):
                        fail('Direct PNG replacement magic changed')
                    changed=replacement
                else:
                    replacement=read_exact(stream,amount)
                    extra=stream.read(1)
                    if type(extra) is not bytes or extra:
                        fail('Native TID replacement must retain its exact inspected extent')
                    if replacement[:128]!=original[offset:offset+128]:
                        fail('Fixed-native-TID replacement changed its qualified header')
                    changed[offset:offset+amount]=replacement
            if nested and list(walk_offsets(changed))!=list(walk_offsets(original)):
                fail('Replacement changed native CL3 links or index metadata')
            return bytes(changed) if changed!=original else None

        compact(source,DirectoryMirror(output,base),transform,check=check)
        if digest(source)!=index.state[1]:
            fail('Original PAC changed during gallery rebuild')
