# SPDX-License-Identifier: GPL-3.0-only
"""Same-size DDS replacement in the exact ordinary Death Mark UI YPAC pair."""
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .death_mark1_exgr_zip import aliases, emit, graphic_spans, read, validate_graphic_replacement
from .death_mark1_ypac import directory
from .death_mark1_ui_dds import HEAD, describe


ID='vn_death_mark_exgr:ypac-ui'
VARIANT='death-mark-ypac-ui-dds-v1'
DATA='resource/ui.dat'
HED='resource/ui.hed'
DATA_SIZE=261281856
BLOCK=1024*1024


@dataclass(frozen=True)
class State:
    metadata: bytes
    entries: tuple
    content_pins: tuple[bytes, ...]


def copy_range(source,offset,length,output=None):
    source.seek(offset)
    checksum=sha256()
    while length:
        chunk=source.read(min(BLOCK,length))
        if type(chunk) is not bytes or not 0<len(chunk)<=min(BLOCK,length):
            raise GameAssetError('stream','Death Mark UI range read stopped early')
        checksum.update(chunk)
        length-=len(chunk)
        if output is not None and output.write(chunk)!=len(chunk):
            raise GameAssetError('stream','Death Mark UI output stopped early')
    return checksum.digest()


class DeathMarkUiPackage:
    api_version=2
    batch_read_api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True
    data_name,hed_name=DATA,HED
    exact_size,row_count=DATA_SIZE,20
    suffix='.dds'
    variant=VARIANT

    def validate_config(self,config):
        if dict(config)!={'variant':self.variant}:
            raise GameAssetError('config','Choose the exact Death Mark UI YPAC')

    def validate_context(self,config,*,context):
        self.validate_config(config)

    def streams(self,data):
        if set(data)!={self.data_name,self.hed_name} or aliases(data[self.data_name],data[self.hed_name]):
            raise GameAssetError('sources','Expected exactly the separate Death Mark UI HED and DAT')
        return data[self.data_name],data[self.hed_name]

    def projection(self,data,entries):
        return tuple((row.begin,row.end,row.name) for row in entries)

    def validate_member(self,data,begin,value,public):
        data.seek(begin)
        if len(value)!=public.size or value[:HEAD]!=data.read(HEAD):
            raise GameAssetError('bounds','Death Mark UI replacement changed the exact DDS header or length')
        describe(value)

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        data,header=self.streams(sources)
        metadata=read(header,65536)
        data.seek(0,2)
        size=data.tell()
        if size!=self.exact_size:
            raise GameAssetError('variant','Death Mark UI data size differs from the exact Windows edition')
        entries=directory(metadata,size)
        if len(entries)!=self.row_count or any(not item.name.endswith(self.suffix) for item in entries):
            raise GameAssetError('variant','Unsupported exact Death Mark YPAC image directory')
        pins=tuple(copy_range(data,row.begin,row.end-row.begin) for row in entries)
        projected=self.projection(data,entries)
        public=tuple(ArchiveMember(f'picture-{index:04}',name,stop-start)
                     for index,(start,stop,name) in enumerate(projected))
        return ArchiveIndex(self.codec_id,public,State(metadata,tuple(zip(entries,projected,strict=True)),pins))

    def checked(self,sources,index,config,context):
        now=self.inspect(sources,config,context=context)
        if type(index) is not ArchiveIndex or now!=index or now.state!=index.state:
            raise GameAssetError('snapshot','Death Mark native UI assets changed')
        return now

    def read_member(self,sources,index,key,output,config,*,context):
        self.read_members(sources,index,(key,),lambda _:nullcontext(output),config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        native=self.checked(sources,index,config,context)
        data,header=self.streams(sources)
        if type(keys) is not tuple or len(keys)>self.row_count or len(keys)!=len(set(keys)) or not callable(open_output):
            raise GameAssetError('key','Expected bounded distinct Death Mark UI member keys')
        for key in keys:
            row=native.member(key)
            ordinal=int(row.key.split('-')[-1])
            member,(lo,hi,_)=native.state.entries[ordinal]
            with open_output(key) as destination:
                if aliases(destination,data) or aliases(destination,header) or destination.tell():
                    raise GameAssetError('stream','Death Mark UI output must be empty and independent')
                observed=copy_range(data,lo,row.size,destination)
            if observed!=copy_range(data,lo,hi-lo) or copy_range(data,member.begin,member.end-member.begin)!=native.state.content_pins[ordinal]:
                raise GameAssetError('snapshot','Death Mark UI source pixels changed during extraction')

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        native=self.checked(sources,index,config,context)
        data,header=self.streams(sources)
        body_out,meta_out=self.streams(outputs)
        input_streams=(*sources.values(),*outputs.values())
        if any(aliases(src,out) for src in sources.values() for out in outputs.values()):
            raise GameAssetError('stream','Death Mark UI input/output must be independent')
        for key,source in replacements.items():
            native.member(key)
            if any(aliases(source,stream) for stream in input_streams):
                raise GameAssetError('stream','Death Mark UI replacement must be independent')
        with TemporaryFile(mode='w+b') as staged:
            for ordinal,(public,(member,(lo,hi,_))) in enumerate(zip(native.members,native.state.entries,strict=True)):
                if public.key not in replacements:
                    digest=copy_range(data,member.begin,member.end-member.begin,staged)
                    if digest!=native.state.content_pins[ordinal]:
                        raise GameAssetError('snapshot','Death Mark original UI member changed')
                    continue
                value=read(replacements[public.key],public.size)
                self.validate_member(data,lo,value,public)
                copy_range(data,member.begin,lo-member.begin,staged)
                if staged.write(value)!=len(value):
                    raise GameAssetError('stream','Death Mark UI temporary output stopped early')
                copy_range(data,hi,member.end-hi,staged)
            if staged.tell()!=self.exact_size:
                raise GameAssetError('bounds','Death Mark UI rewrite changed YPAC member offsets')
            self.checked(sources,index,config,context)
            if body_out.tell() or meta_out.tell():
                raise GameAssetError('stream','Death Mark UI outputs must be empty')
            copy_range(staged,0,self.exact_size,body_out)
            emit(meta_out,native.state.metadata)


class DeathMarkPortraits(DeathMarkUiPackage):
    codec_id='vn_death_mark_exgr:ypac-portraits'
    data_name='resource/graphic_pc_portrait.dat'
    hed_name='resource/graphic_pc_portrait.hed'
    exact_size=151759840
    row_count=76
    suffix='.exg'
    variant='death-mark-ypac-portraits-exgr-v1'

    def projection(self,data,entries):
        records=[]
        for row in entries:
            data.seek(row.begin)
            raw=data.read(row.end-row.begin)
            stop,spans=graphic_spans(raw,0,len(raw),full=True)
            if stop!=len(raw) or len(spans)!=1 or not spans[0][0].startswith('plane-'):
                raise GameAssetError('variant','Expected one exact Death Mark BGRA plane per portrait')
            _,lo,hi=spans[0]
            records.append((row.begin+lo,row.begin+hi,row.name+'.bgra'))
        return tuple(records)

    def validate_member(self,data,begin,value,public):
        data.seek(begin)
        validate_graphic_replacement(public.key,data.read(public.size),value)
