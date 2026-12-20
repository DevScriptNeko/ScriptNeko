# SPDX-License-Identifier: GPL-3.0-only
"""Paired HED/DAT graphic projection using native YPAC boundaries."""
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, GameAssetError

from .death_mark1_exgr_zip import (MAX_ZIP, aliases, emit, graphic_spans, members, read, repack,
                                  unwrap_zip, validate_graphic_replacement)
from .death_mark1_ypac import directory


ID='vn_death_mark_exgr:ypac-animation-zip'
VARIANT='death-mark-ypac-v2-exgr-animations-v1'


@dataclass(frozen=True)
class State:
    data_sha: bytes
    hed_sha: bytes
    body_begin: int
    central_begin: int
    spans: tuple


class DeathMarkAnimationZip:
    api_version=2
    batch_read_api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True
    variant=VARIANT
    validate_replacement = staticmethod(validate_graphic_replacement)

    @classmethod
    def validate_config(cls,config):
        if (set(config)!={'variant','data','header'} or config['variant']!=cls.variant
                or any(type(config[key]) is not str or not config[key].startswith('resource/graphic') for key in ('data','header'))
                or not config['data'].endswith('_dat.zip') or not config['header'].endswith('_hed.zip')
                or config['data'][:-8]!=config['header'][:-8]):
            raise GameAssetError('config','Select the paired Death Mark YPAC animation files')

    def validate_context(self,config,*,context):
        self.validate_config(config)

    @staticmethod
    def streams(files,config):
        if set(files)!={config['data'],config['header']}:
            raise GameAssetError('sources','Expected precisely the native HED and DAT')
        data,meta=files[config['data']],files[config['header']]
        if aliases(data,meta):
            raise GameAssetError('sources','Native HED and DAT must be independent')
        return data,meta

    @classmethod
    def opened(cls,data_zip,hed_zip):
        begin,central,body=unwrap_zip(data_zip)
        _,_,metadata=unwrap_zip(hed_zip)
        spans=[]
        for number,item in enumerate(directory(metadata,len(body))):
            if item.name.lower().endswith('.exg'):
                end,graphics=graphic_spans(body,item.begin,item.end,full=True,prefix=f'ypac-{number:03d}-')
                if end!=item.end:
                    raise GameAssetError('variant','Death Mark EXGr member does not close at its YPAC boundary')
                spans.extend(graphics)
        if not spans:
            raise GameAssetError('variant','Death Mark animation bundle has no exact image planes')
        state=State(sha256(data_zip).digest(),sha256(hed_zip).digest(),begin,central,tuple(spans))
        return ArchiveIndex(cls.codec_id,members(spans),state),body

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        dat,hed=self.streams(sources,config)
        return self.opened(read(dat,MAX_ZIP),read(hed,64*1024))[0]

    def checked(self,sources,index,config,context):
        self.validate_context(config,context=context)
        dat,hed=self.streams(sources,config)
        raw,meta=read(dat,MAX_ZIP),read(hed,64*1024)
        current,body=self.opened(raw,meta)
        if type(index) is not ArchiveIndex or index!=current or index.state!=current.state:
            raise GameAssetError('snapshot','Death Mark native graphic pair or directory changed')
        return raw,meta,body,current.state

    def read_member(self,sources,index,key,output,config,*,context):
        self.read_members(sources,index,(key,),lambda _:nullcontext(output),config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        _,_,body,state=self.checked(sources,index,config,context)
        if type(keys) is not tuple or len(keys)>len(state.spans) or len(keys)!=len(set(keys)) or not callable(open_output):
            raise GameAssetError('key','Expected unique native Death Mark image member keys')
        indexed={key:(lo,hi) for key,lo,hi in state.spans}
        for key in keys:
            index.member(key)
            lo,hi=indexed[key]
            with open_output(key) as output:
                if any(aliases(output,f) for f in sources.values()):
                    raise GameAssetError('stream','Death Mark graphic output aliases its source')
                emit(output,body[lo:hi])

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        original,metadata,body,state=self.checked(sources,index,config,context)
        data_out,meta_out=self.streams(outputs,config)
        pinned=(*sources.values(),*outputs.values())
        if any(aliases(src,out) for src in sources.values() for out in outputs.values()):
            raise GameAssetError('stream','Death Mark package input and output must be independent')
        data=bytearray(body)
        indexed={key:(lo,hi) for key,lo,hi in state.spans}
        for key,stream in replacements.items():
            index.member(key)
            if any(aliases(stream,native) for native in pinned):
                raise GameAssetError('stream','Death Mark image replacement aliases its native carrier')
            lo,hi=indexed[key]
            replacement=read(stream,hi-lo)
            self.validate_replacement(key,body[lo:hi],replacement)
            data[lo:hi]=replacement
        result=original
        if data!=body:
            result=repack(original,state.body_begin,state.central_begin,data)
            native,verified=self.opened(result,metadata)
            if native.members!=index.members or verified!=data:
                raise GameAssetError('metadata','Death Mark animation rebuild failed same-size native readback')
        data_input,meta_input=self.streams(sources,config)
        if read(data_input,MAX_ZIP)!=original or read(meta_input,64*1024)!=metadata:
            raise GameAssetError('snapshot','Death Mark graphic pair changed during rebuild')
        emit(data_out,result)
        emit(meta_out,metadata)
