# SPDX-License-Identifier: GPL-3.0-only
"""Separate qualified compact/plain HPB transport, keeping uint32 wire bounds.

Native PC facts: external offsets are zero-extended into the 64-bit Win32 seek;
expanded-size zero selects the direct native-read branch. Only selected outer
HLZS payloads change representation. Only the reviewed zero transport padding
may move; nonzero transport metadata rejects conversion. Existing append-only
package behavior is unchanged.
"""
from io import BytesIO
from struct import unpack_from
from zlib import crc32
from scriptneko.sdk import ArchiveIndex,GameAssetError,FormatError
from .complete_package import (CompleteHuneX,capture,unchanged,digest,table,body,stored_member,
                               fail,COMMON,VOLUMES,MAX_COMMON,MAX_BYTES,CHUNK)
from .hesl import HeslArchive,alias,read,write
from .hesl import VARIANT as HESL
from .hlzs import HEAD
from .hpb import U32

ID='vn_hunex_pc:compact-native-localization'
VARIANT='hunex-pc-compact-plain-native-localization-v1'
MAX_VOLUME=2**32-1


def copy_span(source,output,start,size):
    source.seek(start)
    while size:
        chunk=source.read(min(CHUNK,size))
        if type(chunk)is not bytes or not chunk or len(chunk)>size:fail('stream','Incomplete compact native source range')
        if output.write(chunk)!=len(chunk):fail('stream','Incomplete compact native output range')
        size-=len(chunk)


def emit(output,raw):
    for at in range(0,len(raw),CHUNK):
        chunk=bytes(raw[at:at+CHUNK])
        if output.write(chunk)!=len(chunk):fail('stream','Incomplete compact native output')


def transport_opaque(stored,row):
    if not row.expanded:return b''
    if len(stored)<32:fail('variant','Truncated original HLZS transport')
    magic,version,size,expanded=HEAD.unpack_from(stored)
    if magic!=b'HLZS'or version!=0x1000 or expanded!=row.expanded or not 1<=size<=len(stored)-32:
        fail('variant','Unknown original HLZS transport metadata')
    opaque=stored[16:32]+stored[32+size:]
    if any(opaque):fail('variant','Nonzero HLZS transport metadata is outside compact/plain qualification')
    return opaque


def relocated_record(metadata,row,offset,raw=None):
    """Unselected rows relocate only their offset; selected rows become plain."""
    size=row.stored if raw is None else len(raw)
    if not 0<=offset<=MAX_VOLUME or offset+size>MAX_VOLUME:fail('limit','Compact native output exceeds uint32 4GiB bound')
    U32.pack_into(metadata,row.record+4,offset)
    if raw is not None:
        for relative,value in((8,len(raw)),(12,0),(16,crc32(raw)),(20,0)):
            U32.pack_into(metadata,row.record+relative,value)


class CompactHuneX(CompleteHuneX):
    codec_id=ID

    def validate_config(self,config):
        cfg=capture(config,3)
        if set(cfg)!={'variant','script_file'}or cfg['variant']!=VARIANT:
            fail('config','Select the separate compact/plain native HuneX variant')
        from .complete_package import VARIANT as APPEND
        super().validate_config({'variant':APPEND,'script_file':cfg['script_file']})

    def snapshot(self,sources,config,context):
        previous=super().snapshot(sources,config,context)
        if previous.codec_id==ID:return previous
        from .ui_name_labels import HeseNameEntryLabels,VARIANT as NAME_LABELS
        for _,binding in previous.state.bindings:
            if self.name_entry(binding):
                try:HeseNameEntryLabels().parse(self.projected(sources,previous,binding),{'variant':NAME_LABELS})
                except FormatError as error:raise GameAssetError(error.diagnostic.code,str(error))from error
        result=ArchiveIndex(ID,previous.members,previous.state)
        self._cache=result
        return result

    @staticmethod
    def name_entry(binding):
        return binding.kind=='ui'and binding.name.rsplit('/',1)[-1].startswith('dialog_name_')

    def canonical(self,binding,old,candidate):
        if not self.name_entry(binding):return super().canonical(binding,old,candidate)
        from .ui_name_labels import HeseNameEntryLabels,VARIANT as NAME_LABELS
        codec=HeseNameEntryLabels();cfg={'variant':NAME_LABELS}
        before,after=codec.parse(old,cfg),codec.parse(candidate,cfg)
        if tuple(u.key for u in before.units)!=tuple(u.key for u in after.units):
            fail('variant','Native name-entry label identities changed')
        targets={a.key:b.source for a,b in zip(before.units,after.units,strict=True)if a.source!=b.source}
        if codec.render(before,targets,cfg)!=candidate:
            fail('variant','Native name-entry keyboard/program fields cannot be edited')

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.checked(sources,index,config,context)
        inputs=capture(sources,5);changes=capture(replacements,len(fresh.members)+1);sinks=capture(outputs,5)
        bindings=dict(fresh.state.bindings)
        if set(sinks)!=set(inputs)or set(changes)-set(bindings):fail('sources','Unknown compact native replacement or physical output')
        streams=[*inputs.values(),*changes.values(),*sinks.values()]
        if any(alias(a,b)for i,a in enumerate(streams)for b in streams[i+1:]):fail('stream','Compact native inputs, replacements and outputs must be independent')
        if any(s.seek(0,2)for s in sinks.values()):fail('stream','Compact native outputs must start empty')
        pins={key:digest(stream,MAX_BYTES)for key,stream in changes.items()}
        effective={}
        for key,stream in changes.items():
            candidate=read(stream,MAX_BYTES);old=self.projected(inputs,fresh,bindings[key])
            try:self.canonical(bindings[key],old,candidate)
            except FormatError as error:raise GameAssetError(error.diagnostic.code,str(error))from error
            if candidate!=old:effective[key]=bindings[key]
            del candidate,old
        def stable():
            if(not unchanged(sources,inputs)or not unchanged(replacements,changes)or not unchanged(outputs,sinks)):
                fail('conflict','Compact native source/replacement/output mapping changed')
            if any(digest(changes[k],MAX_BYTES)!=value for k,value in pins.items()):
                fail('conflict','Compact native replacement changed during export')
        selected={}
        for key,binding in effective.items():
            if binding.kind!='story':selected.setdefault((binding.group,binding.rows[0]),[]).append((key,binding))
        def size_of(key,binding):
            size=pins[key][0]-(len(fresh.state.charset)if binding.kind=='ui'else 0)
            if not 1<=size<=MAX_BYTES:fail('limit','Compact native target exceeds256MiB')
            return size
        def candidate_native(key,binding):
            raw=read(changes[key],MAX_BYTES)
            return raw[len(fresh.state.charset):]if binding.kind=='ui'else raw
        def child_groups(edits,depth):
            direct=[(k,b)for k,b in edits if len(b.rows)==depth]
            if direct:
                if len(direct)!=1 or len(edits)!=1:fail('variant','Conflicting compact parent/child edits')
                return direct[0],None
            groups={}
            for key,binding in edits:groups.setdefault(binding.rows[depth],[]).append((key,binding))
            return None,groups
        def plan_tree(old,edits,depth):
            direct,groups=child_groups(edits,depth)
            if direct:return size_of(*direct)
            rows=sorted(table(old,len(old),True),key=lambda r:r.offset)
            if set(groups)-set(rows):fail('variant','Compact child indices differ from native directory')
            position=rows[0].offset
            for ordinal,row in enumerate(rows):
                position=(position+63)&~63
                if row in groups:
                    # No installed selected nested child uses compression. The
                    # reviewed direct-memory HPAC getter does not qualify a
                    # newly invented compressed nested-child decode route.
                    if row.expanded:fail('variant','Selected compressed nested child is outside the compact qualification')
                    native=body(BytesIO(old),row)
                    position+=plan_tree(native,groups[row],depth+1)
                else:position+=row.stored
                following=rows[ordinal+1].offset if ordinal+1<len(rows)else len(old)
                position+=following-row.offset-row.stored
            if position>MAX_BYTES:fail('limit','Compacted native parent exceeds256MiB')
            return position
        def compact_tree(old,edits,depth):
            direct,groups=child_groups(edits,depth)
            if direct:return candidate_native(*direct)
            rows=sorted(table(old,len(old),True),key=lambda r:r.offset)
            if set(groups)-set(rows):fail('variant','Compact child indices differ from native directory')
            result=bytearray(old[:rows[0].offset])
            for ordinal,row in enumerate(rows):
                offset=(len(result)+63)&~63;result.extend(bytes(offset-len(result)))
                if row in groups:
                    if row.expanded:fail('variant','Selected compressed nested child is outside compact qualification')
                    native=body(BytesIO(old),row);raw=compact_tree(native,groups[row],depth+1)
                    emit(BytesAppend(result),raw);relocated_record(result,row,offset,raw)
                    del native,raw
                else:
                    result.extend(old[row.offset:row.offset+row.stored]);relocated_record(result,row,offset)
                following=rows[ordinal+1].offset if ordinal+1<len(rows)else len(old)
                result.extend(old[row.offset+row.stored:following])
                if len(result)>MAX_BYTES:fail('limit','Compacted native parent exceeds256MiB')
            result=bytes(result);table(result,len(result),True)
            return result
        # Complete size planning precedes writes. Plans retain only row metadata
        # and lengths; target bodies are re-read one parent at a time.
        plans={}
        directories={g:bytearray(blob)for g,blob in fresh.state.directories}
        for group,name in VOLUMES.items():
            if not any(g==group for g,_ in selected):continue
            source=inputs[name];rows=sorted(table(bytes(directories[group]),source.seek(0,2),False),key=lambda r:r.offset)
            position=rows[0].offset;items=[]
            for ordinal,row in enumerate(rows):
                position=(position+63)&~63;edits=selected.get((group,row));offset=position
                if edits:
                    stored=stored_member(source,row);native=body(source,row)
                    payload_size=plan_tree(native,edits,1);opaque=transport_opaque(stored,row)
                    position+=payload_size+len(opaque)
                    del stored,native
                else:payload_size=row.stored;opaque=b'';position+=row.stored
                following=rows[ordinal+1].offset if ordinal+1<len(rows)else source.seek(0,2)
                gap=following-row.offset-row.stored
                position+=gap
                if position>MAX_VOLUME:fail('limit','Compacted native HPB forecast exceeds uint32 4GiB bound')
                items.append((row,offset,payload_size,opaque,gap))
            plans[group]=(position,items)
        stable();self.checked(sources,index,config,context)
        script=fresh.state.script;story={b.story_key:changes[k]for k,b in effective.items()if b.kind=='story'}
        if story:HeslArchive().rebuild(inputs[script],fresh.state.story_index,story,sinks[script],{'variant':HESL})
        else:copy_span(inputs[script],sinks[script],0,inputs[script].seek(0,2))
        for group,name in VOLUMES.items():
            source,output=inputs[name],sinks[name]
            if group not in plans:
                copy_span(source,output,0,source.seek(0,2));continue
            expected,items=plans[group];copy_span(source,output,0,items[0][0].offset)
            for row,offset,size,opaque,gap in items:
                current=output.tell()
                if current>offset:fail('stream','Compact native output position exceeds its plan')
                emit(output,bytes(offset-current))
                edits=selected.get((group,row))
                if edits:
                    native=body(source,row);raw=compact_tree(native,edits,1)
                    if len(raw)!=size:fail('conflict','Compact native body size differs from its plan')
                    relocated_record(directories[group],row,offset,raw);emit(output,raw);emit(output,opaque)
                    del native,raw
                else:
                    relocated_record(directories[group],row,offset)
                    copy_span(source,output,row.offset,row.stored)
                copy_span(source,output,row.offset+row.stored,gap)
            if output.tell()!=expected:fail('conflict','Compact native volume size differs from its plan')
        root=bytearray(fresh.state.common)
        for group,metadata in directories.items():
            row=next(r for r in fresh.state.outer if r.name==group)
            if row.expanded or len(metadata)!=row.stored:fail('variant','Unsupported native external-directory carrier')
            root[row.offset:row.offset+row.stored]=metadata
            relocated_record(root,row,row.offset,metadata)
        for(group,row),edits in selected.items():
            if group is not None:continue
            if row.expanded:fail('variant','Selected compressed root child is outside compact qualification')
            raw=compact_tree(body(BytesIO(fresh.state.common),row),edits,1)
            if len(raw)==row.stored:offset=row.offset;root[offset:offset+len(raw)]=raw
            else:
                offset=(len(root)+63)&~63
                if offset+len(raw)>MAX_COMMON:fail('limit','Compact common archive exceeds32MiB')
                root.extend(bytes(offset-len(root)));root.extend(raw)
            relocated_record(root,row,offset,raw)
        table(bytes(root),len(root),True);write(sinks[COMMON],bytes(root))
        stable();self.checked(sources,index,config,context)


class BytesAppend:
    """Bounded native parent construction without a full temporary wire copy."""
    def __init__(self,target):self.target=target
    def write(self,raw):self.target.extend(raw);return len(raw)
