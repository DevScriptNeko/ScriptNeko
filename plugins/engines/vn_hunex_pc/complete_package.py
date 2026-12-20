# SPDX-License-Identifier: GPL-3.0-only
"""One-owner native HESL/HPAC/HPB localization graph for qualified PC HuneX.

Source dialogue charsets, native UI tables, raster images and font atlases share
one package, so native charset dependencies never duplicate physical ownership.
Unknown siblings remain opaque; only canonical format/image edits are admitted.
"""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import Struct
from zlib import crc32

from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,FormatError
from scriptneko.sdk import native_context_to_dict
from .hesl import HeslArchive,VARIANT as HESL,alias,read,write,directory
from .dialogue import HeseDialogue,VARIANT as STORY
from .hpb import Row,HEAD,ROW,U32,COMMON,VOLUMES,MAX_COMMON,CHUNK
from .hlzs_complete import unpack,pack,pack_chunks,encoded_size,MAX_BYTES
from .hfnt import HfntPal4,VARIANT as HFNT,layout as font_layout

ID='vn_hunex_pc:complete-native-localization'
VARIANT='hunex-pc-complete-native-localization-v1'
LOCALES={'en':'eng','ja':'jpn','es':'spa','zh-Hant':'zhtw'}
MAX_VOLUME=2**32-1
HESL_CONFIG={'variant':HESL}


def fail(code,message):raise GameAssetError(code,message)


def capture(value,maximum):
    if not isinstance(value,Mapping):fail('mapping','Expected a bounded mapping')
    result={}
    for key,item in value.items():
        if type(key)is not str or key in result or len(result)>=maximum:
            fail('mapping','Invalid, repeated or excessive mapping keys')
        result[key]=item
    return result


def unchanged(original,captured):
    return set(original)==set(captured)and all(original[k]is v for k,v in captured.items())


def digest(stream,maximum=MAX_VOLUME):
    size=stream.seek(0,2)
    if type(size)is not int or not 1<=size<=maximum:fail('limit','Native source exceeds its byte bound')
    stream.seek(0);value=sha256();left=size
    while left:
        chunk=stream.read(min(CHUNK,left))
        if type(chunk)is not bytes or not chunk or len(chunk)>left:fail('stream','Incomplete native source')
        value.update(chunk);left-=len(chunk)
    if stream.seek(0,2)!=size:fail('conflict','Native source changed while hashing')
    return size,value.digest()


def table(raw,volume_size,embedded):
    """Same original PC HPAC layout with separately enlarged member bodies."""
    if type(raw)is not bytes or len(raw)<HEAD.size or raw[:8]!=b'HPAC\0\x10\0\0':
        fail('variant','Expected a qualified PC HPAC directory')
    _,_,count,header,names,_,_,_=HEAD.unpack_from(raw)
    if(not 1<=count<=8192 or HEAD.size+ROW.size*count>names or not names<header<=len(raw)
            or(not embedded and header!=len(raw))):fail('bounds','Invalid complete HPAC table/name boundaries')
    fields=raw[names:header].split(b'\0',count)
    if len(fields)!=count+1 or any(fields[-1]):fail('variant','Invalid complete HPAC name padding')
    rows=[];seen=set()
    for i,field in enumerate(fields[:-1]):
        try:name=field.decode('utf8')
        except UnicodeDecodeError as error:raise GameAssetError('path','Invalid native HPAC name encoding')from error
        if(not name or len(name)>120 or name.casefold()in seen
                or any(not(c.isalnum()or c in '_-.')for c in name)):fail('path','Unsafe or repeated native HPAC name')
        seen.add(name.casefold());record=HEAD.size+i*ROW.size
        _,offset,stored,expanded,checksum,expanded_checksum,_,_=ROW.unpack_from(raw,record)
        if(offset<(header if embedded else 0)or offset+stored>volume_size or not 0<stored<=MAX_BYTES
                or not 0<=expanded<=MAX_BYTES or(not expanded and expanded_checksum)):
            fail('bounds','Complete native HPAC extent or expansion is invalid')
        rows.append(Row(name,offset,stored,expanded,checksum,expanded_checksum,record))
    spans=sorted((r.offset,r.offset+r.stored)for r in rows)
    if any(a[1]>b[0]for a,b in zip(spans,spans[1:])):fail('bounds','Complete native HPAC extents overlap')
    return tuple(rows)


def stored_member(stream,row):
    stream.seek(row.offset);chunks=[];remaining=row.stored
    while remaining:
        chunk=stream.read(min(CHUNK,remaining))
        if type(chunk)is not bytes or not chunk or len(chunk)>remaining:fail('stream','Incomplete native HPAC member')
        chunks.append(chunk);remaining-=len(chunk)
    raw=b''.join(chunks)
    if type(raw)is not bytes or len(raw)!=row.stored or crc32(raw)!=row.crc:
        fail('checksum','Native HPAC stored member CRC does not match')
    return raw


def expand(raw,row):
    if not row.expanded:return raw
    result=unpack(raw,row.expanded)
    if crc32(result)!=row.expanded_crc:fail('checksum','Native HPAC expanded member CRC does not match')
    return result


def body(stream,row):return expand(stored_member(stream,row),row)


def patch_row(metadata,row,offset,stored,native):
    patch_row_values(metadata,row,offset,len(stored),crc32(stored),native)


def patch_row_values(metadata,row,offset,stored_size,checksum,native):
    if not 0<=offset<=MAX_VOLUME or offset+stored_size>MAX_VOLUME:fail('limit','Native HPB output would exceed its uint32 4GiB bound')
    for relative,value in((4,offset),(8,stored_size),(12,len(native)if row.expanded else 0),
                          (16,checksum),(20,crc32(native)if row.expanded else 0)):
        U32.pack_into(metadata,row.record+relative,value)


@dataclass(frozen=True)
class Binding:
    kind:str
    group:str|None
    rows:tuple
    name:str
    size:int
    story_key:str|None=None


@dataclass(frozen=True)
class State:
    pins:tuple
    language:tuple
    script:str
    bindings:tuple
    ignored:tuple
    common:bytes
    outer:tuple
    directories:tuple
    story_index:object
    charset:bytes


class CompleteHuneX:
    api_version=2
    codec_id=ID
    version='1.0.0'
    can_write=True
    batch_read_api_version=1

    def validate_config(self,config):
        cfg=capture(config,3)
        if(set(cfg)!={'variant','script_file'}or cfg['variant']!=VARIANT
                or cfg['script_file']not in{f'data/script_{s}.heslnk'for s in LOCALES.values()}):
            fail('config','Select the explicit complete native HuneX package and source script')

    def validate_context(self,config,*,context):
        self.validate_config(config);language=native_context_to_dict(context)
        if LOCALES.get(language['source_locale'])is None or config['script_file']!=f"data/script_{LOCALES[language['source_locale']]}.heslnk":
            fail('context','Native HESL script and selected source/UI locale differ')

    def sources(self,sources,config,context):
        cfg=capture(config,3);self.validate_context(cfg,context=context)
        inputs=capture(sources,5);script=cfg['script_file']
        if set(inputs)!={COMMON,*VOLUMES.values(),script}:fail('sources','Supply the common index, both HPB volumes and selected HESL script')
        streams=list(inputs.values())
        if any(alias(a,b)for i,a in enumerate(streams)for b in streams[i+1:]):fail('stream','Native inputs must be independent')
        pins=tuple((name,*digest(stream,MAX_COMMON if name==COMMON else 64*1024**2 if name==script else MAX_VOLUME))for name,stream in sorted(inputs.items()))
        if not unchanged(sources,inputs)or dict(config)!=cfg:fail('conflict','Native source/config mapping changed')
        return inputs,cfg,pins

    def snapshot(self,sources,config,context):
        inputs,cfg,pins=self.sources(sources,config,context);language=tuple(native_context_to_dict(context).items())
        cache=getattr(self,'_cache',None)
        if cache and cache.state.pins==pins and cache.state.language==language and cache.state.script==cfg['script_file']:
            return cache
        script=cfg['script_file'];archive=HeslArchive()
        story_index,story_raw,story_rows,charset=archive.project(inputs[script],HESL_CONFIG)
        bindings=[];members=[];ignored=[]
        for member,row in zip(story_index.members,story_rows,strict=True):
            if row.name=='charset':continue
            key='story-'+member.key;name='story/'+row.name+'.hese'
            binding=Binding('story',None,(),name,member.size,member.key)
            HeseDialogue().parse(charset+story_raw[row.start:row.start+row.size],{'variant':STORY})
            bindings.append((key,binding));members.append(ArchiveMember(key,name,member.size,binding))
        common=read(inputs[COMMON],MAX_COMMON);outer=table(common,len(common),True)
        outer_by_name={r.name:r for r in outer}
        if not {'dialog',*VOLUMES}<=set(outer_by_name):fail('variant','Missing native image volume directories')
        suffix=LOCALES[dict(language)['source_locale']]
        directories=[]
        def classify(native,group,rows,path,key,depth=0):
            if depth>3:fail('limit','Native HPAC nesting exceeds its qualified bound')
            signature=native[:4]
            if signature==b'HPAC':
                for ordinal,child in enumerate(table(native,len(native),True)):
                    raw=expand(stored_member(BytesIO(native),child),child)
                    classify(raw,group,rows+(child,),path+'/'+child.name,key+f'-{ordinal:04d}',depth+1)
                return
            kind=None
            if signature==b'HGTC':
                from .hgtc_growth import layout as image_layout
                image_layout(native,len(native));kind='image';name='images/'+path+'.hgtc'
            elif signature==b'HFNT':
                font_layout(native);kind='font';name='fonts/'+path+'.hfnt'
            elif signature==b'HESE':
                leaf=path.rsplit('/',1)[-1]
                matches=[locale for locale in LOCALES.values()if leaf.endswith('_'+locale)]
                if len(matches)!=1:fail('variant','Native UI HESE lacks an unambiguous source locale')
                if matches[0]!=suffix:
                    ignored.append((path,'foreign UI locale retained opaque'));return
                from .ui_dialogue import HeseUiTables,VARIANT as UI
                try:HeseUiTables().parse(charset+native,{'variant':UI})
                except FormatError as error:
                    raise GameAssetError('variant',f'Native UI {path}: {error}')from error
                kind='ui';name='ui/'+path+'.hese'
            if kind:
                binding=Binding(kind,group,rows,name,len(native)+(len(charset)if kind=='ui'else 0))
                typed=kind+'-'+key
                bindings.append((typed,binding));members.append(ArchiveMember(typed,name,binding.size,binding))
            else:ignored.append((path,'opaque native sibling '+signature.hex()))
        for ordinal,row in enumerate(outer):
            native=expand(stored_member(BytesIO(common),row),row)
            if row.name in VOLUMES:
                group=row.name;directories.append((group,native))
                size=dict((n,s)for n,s,_ in pins)[VOLUMES[group]]
                for number,slot in enumerate(table(native,size,False)):
                    if slot.stored==16 and not slot.expanded and not slot.crc:
                        inputs[VOLUMES[group]].seek(slot.offset)
                        if inputs[VOLUMES[group]].read(16)==bytes(16):
                            ignored.append((group+'/'+slot.name,'empty native chapter sentinel'));continue
                    classify(body(inputs[VOLUMES[group]],slot),group,(slot,),group+'/'+slot.name,group+f'-{number:04d}')
            elif row.name in ('voice','bgm'):
                ignored.append((row.name,'external audio directory retained opaque'))
            else:classify(native,None,(row,),row.name,'root'+f'-{ordinal:04d}')
        state=State(pins,language,script,tuple(bindings),tuple(ignored),common,outer,tuple(directories),story_index,charset)
        result=ArchiveIndex(ID,tuple(members),state)
        if self.sources(sources,config,context)[-1]!=pins:fail('conflict','Native sources changed during classification')
        self._cache=result
        return result

    def inspect(self,sources,config,*,context):return self.snapshot(sources,config,context)

    def checked(self,sources,index,config,context):
        fresh=self.snapshot(sources,config,context)
        if(type(index)is not ArchiveIndex or index!=fresh or index.state!=fresh.state
                or any(index._members_by_key.get(m.key)is not m for m in index.members)):
            fail('snapshot','Complete native HuneX snapshot changed')
        return fresh

    def projected(self,inputs,index,binding):
        if binding.kind=='story':
            output=BytesIO();HeslArchive().read_member(inputs[index.state.script],index.state.story_index,binding.story_key,output,HESL_CONFIG)
            return output.getvalue()
        raw=None
        for ordinal,row in enumerate(binding.rows):
            source=BytesIO(index.state.common)if ordinal==0 and binding.group is None else inputs[VOLUMES[binding.group]]if ordinal==0 else BytesIO(raw)
            raw=body(source,row)
        return index.state.charset+raw if binding.kind=='ui'else raw

    def read_member(self,sources,index,key,output,config,*,context):
        @contextmanager
        def target(_):yield output
        return self.read_members(sources,index,(key,),target,config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        fresh=self.checked(sources,index,config,context);inputs=capture(sources,5)
        if type(keys)not in(tuple,list):fail('members','Expected exact native member keys')
        selected=tuple(keys);bindings=dict(fresh.state.bindings)
        if len(set(selected))!=len(selected)or any(type(k)is not str or k not in bindings for k in selected):fail('members','Unknown/repeated native member')
        for key in selected:
            raw=self.projected(inputs,fresh,bindings[key])
            with open_output(key)as output:
                if any(alias(output,s)for s in inputs.values()):fail('stream','Native member output aliases its source')
                write(output,raw)
        if tuple(keys)!=selected or not unchanged(sources,inputs):fail('conflict','Native batch inputs changed during callbacks')
        self.checked(sources,index,config,context)

    def canonical(self,binding,old,candidate):
        if old==candidate:return
        if binding.kind in('story','ui'):
            if binding.kind=='story':codec,cfg=HeseDialogue(),{'variant':STORY}
            else:
                from .ui_dialogue import HeseUiTables,VARIANT as UI
                codec,cfg=HeseUiTables(),{'variant':UI}
            before,after=codec.parse(old,cfg),codec.parse(candidate,cfg)
            if tuple(u.key for u in before.units)!=tuple(u.key for u in after.units):fail('variant','Native text unit identities changed')
            changes={a.key:b.source for a,b in zip(before.units,after.units,strict=True)if a.source!=b.source}
            if codec.render(before,changes,cfg)!=candidate:fail('variant','Native text replacement changes protected fields')
        else:
            if binding.kind=='font':codec,cfg=HfntPal4(),{'variant':HFNT}
            else:
                from .hgtc_growth import HgtcGrowingRgba,VARIANT as IMAGE
                codec,cfg=HgtcGrowingRgba(),{'variant':IMAGE}
            before,after=codec.decode(old,cfg),codec.decode(candidate,cfg)
            if tuple(f.frame_id for f in before.frames)!=tuple(f.frame_id for f in after.frames):fail('variant','Native image page identities changed')
            changes={a.frame_id:b.png for a,b in zip(before.frames,after.frames,strict=True)if a.png!=b.png}
            if codec.encode(before,changes,cfg)!=candidate:fail('variant','Native image replacement changes protected fields')

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.checked(sources,index,config,context);inputs=capture(sources,5)
        changes=capture(replacements,len(fresh.members)+1);sinks=capture(outputs,5);bindings=dict(fresh.state.bindings)
        if set(sinks)!=set(inputs)or set(changes)-set(bindings):fail('sources','Unknown native replacement or missing physical output')
        streams=[*inputs.values(),*changes.values(),*sinks.values()]
        if any(alias(a,b)for i,a in enumerate(streams)for b in streams[i+1:]):fail('stream','Native sources/replacements/outputs must be independent')
        if any(s.seek(0,2)for s in sinks.values()):fail('stream','Native outputs must start empty')
        pins={key:digest(stream,MAX_BYTES)for key,stream in changes.items()}
        # Canonical validation precedes physical output writes, without retaining
        # a second gallery or all decoded replacements in memory.
        effective={}
        for key,stream in changes.items():
            candidate=read(stream,MAX_BYTES);old=self.projected(inputs,fresh,bindings[key])
            self.canonical(bindings[key],old,candidate)
            if candidate!=old:effective[key]=bindings[key]
        if changes:del candidate,old
        def stable():
            if not unchanged(sources,inputs)or not unchanged(replacements,changes)or not unchanged(outputs,sinks):fail('conflict','Native package mappings changed')
            if any(digest(changes[k],MAX_BYTES)!=v for k,v in pins.items()):fail('conflict','Native replacement changed during export')
        stable();root=bytearray(fresh.state.common);directories={g:bytearray(b)for g,b in fresh.state.directories}
        story_changes={b.story_key:changes[k]for k,b in effective.items()if b.kind=='story'}
        if story_changes:HeslArchive().rebuild(inputs[fresh.state.script],fresh.state.story_index,story_changes,sinks[fresh.state.script],HESL_CONFIG)
        else:write(sinks[fresh.state.script],read(inputs[fresh.state.script],64*1024**2))
        selected={}
        for key,binding in effective.items():
            if binding.kind!='story':selected.setdefault((binding.group,binding.rows[0]),[]).append((key,binding))
        def replacement_native(key,binding):
            raw=read(changes[key],MAX_BYTES)
            return raw[len(fresh.state.charset):]if binding.kind=='ui'else raw
        def rewrite_tree(old,edits,depth):
            direct=[(k,b)for k,b in edits if len(b.rows)==depth]
            if direct:
                if len(direct)!=1 or len(edits)!=1:fail('variant','Conflicting parent/child native replacements')
                return replacement_native(*direct[0])
            result=bytearray(old);groups={}
            for key,binding in edits:groups.setdefault(binding.rows[depth],[]).append((key,binding))
            for row,children in groups.items():
                template=stored_member(BytesIO(old),row);native=expand(template,row)
                edited=rewrite_tree(native,children,depth+1)
                offset=(len(result)+63)&~63
                size=encoded_size(edited,template)if row.expanded else len(edited)
                if offset+size>MAX_BYTES:fail('limit','Complete embedded HPAC append exceeds256MiB')
                result.extend(bytes(offset-len(result)));checksum=0;written=0
                chunks=pack_chunks(edited,template)if row.expanded else(edited[start:start+CHUNK]for start in range(0,len(edited),CHUNK))
                for chunk in chunks:result.extend(chunk);checksum=crc32(chunk,checksum);written+=len(chunk)
                if written!=size:fail('stream','Complete embedded HPAC encoder length changed')
                patch_row_values(result,row,offset,size,checksum,edited)
                del template,native,edited,chunks
            table(bytes(result),len(result),True)
            return bytes(result)
        for group,name in VOLUMES.items():
            source,output=inputs[name],sinks[name];end=source.seek(0,2);source.seek(0)
            left=end
            while left:
                chunk=source.read(min(CHUNK,left))
                if type(chunk)is not bytes or not chunk:fail('stream','Native HPB source changed during copy')
                if output.write(chunk)!=len(chunk):fail('stream','Incomplete native HPB output')
                left-=len(chunk)
            for(selected_group,row),edits in selected.items():
                if selected_group!=group:continue
                template=stored_member(source,row);native=expand(template,row)
                edited=rewrite_tree(native,edits,1)
                offset=(end+63)&~63
                size=encoded_size(edited,template)if row.expanded else len(edited)
                if offset+size>MAX_VOLUME:fail('limit','Native HPB append would exceed uint32 4GiB; compaction not qualified')
                if output.write(bytes(offset-end))!=offset-end:fail('stream','Incomplete native HPB alignment')
                checksum=0;written=0
                chunks=pack_chunks(edited,template)if row.expanded else(edited[start:start+CHUNK]for start in range(0,len(edited),CHUNK))
                for chunk in chunks:
                    if output.write(chunk)!=len(chunk):fail('stream','Incomplete native HPB append')
                    checksum=crc32(chunk,checksum);written+=len(chunk)
                if written!=size:fail('stream','Complete HPB encoder length changed')
                patch_row_values(directories[group],row,offset,size,checksum,edited);end=offset+size
                del template,native,edited,chunks
            outer=next(r for r in fresh.state.outer if r.name==group);metadata=bytes(directories[group])
            if len(metadata)!=outer.stored:fail('variant','Native external HPAC directory size changed')
            root[outer.offset:outer.offset+outer.stored]=metadata;patch_row(root,outer,outer.offset,metadata,metadata)
        for(group,row),edits in selected.items():
            if group is not None:continue
            template=stored_member(BytesIO(fresh.state.common),row);native=expand(template,row)
            edited=rewrite_tree(native,edits,1);stored=pack(edited,template)if row.expanded else edited
            offset=(len(root)+63)&~63
            if offset+len(stored)>MAX_COMMON:fail('limit','Native common HPAC append exceeds32MiB')
            root.extend(bytes(offset-len(root)));root.extend(stored);patch_row(root,row,offset,stored,edited)
        table(bytes(root),len(root),True);write(sinks[COMMON],bytes(root))
        stable();self.checked(sources,index,config,context)
