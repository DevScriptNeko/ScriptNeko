# SPDX-License-Identifier: GPL-3.0-only
"""Exact same-size loose EXGr texture carrier for the PC memo family."""
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, GameAssetError

from .death_mark1_exgr_zip import aliases, emit, graphic_spans, members, read, validate_graphic_replacement


ID='vn_death_mark_exgr:loose-exgr'
VARIANT='death-mark-loose-exgr-v1'
LIMIT=32*1024**2


def opened(raw):
    stop,spans=graphic_spans(raw,0,len(raw),full=True)
    if stop!=len(raw) or not spans or any(not key.startswith('plane-') for key,_,_ in spans):
        raise GameAssetError('variant','Expected exact standalone true-color Death Mark EXGr')
    public=ArchiveIndex(ID,members(spans),(sha256(raw).digest(),spans))
    return public


class DeathMarkLooseExgr:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        if dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select exact loose Death Mark EXGr')

    def inspect(self,source,config):
        self.validate_config(config)
        return opened(read(source,LIMIT))

    def checked(self,source,index,config):
        self.validate_config(config)
        raw=read(source,LIMIT)
        current=opened(raw)
        if type(index) is not ArchiveIndex or index!=current or index.state!=current.state:
            raise GameAssetError('snapshot','Deaths Mark loose EXGr source changed')
        return raw,current

    def read_member(self,source,index,key,output,config):
        if aliases(source,output):
            raise GameAssetError('stream','Death Mark EXGr member output must be independent')
        raw,native=self.checked(source,index,config)
        native.member(key)
        _,lo,hi=next(geometry for geometry in native.state[1] if geometry[0]==key)
        emit(output,raw[lo:hi])

    def rebuild(self,source,index,replacements,output,config):
        if aliases(source,output):
            raise GameAssetError('stream','Death Mark EXGr output must be independent')
        raw,native=self.checked(source,index,config)
        data=bytearray(raw)
        for key,stream in replacements.items():
            native.member(key)
            if aliases(source,stream) or aliases(output,stream):
                raise GameAssetError('stream','Death Mark EXGr replacements must be independent')
            _,lo,hi=next(geometry for geometry in native.state[1] if geometry[0]==key)
            patch=read(stream,hi-lo)
            validate_graphic_replacement(key,raw[lo:hi],patch)
            data[lo:hi]=patch
        result=bytes(data)
        if opened(result).members!=native.members or read(source,LIMIT)!=raw:
            raise GameAssetError('snapshot','Death Mark loose EXGr changed image descriptor identities')
        emit(output,result)
