# SPDX-License-Identifier: GPL-3.0-only
"""Ashen EXI transport with finite native buffers and SDK-sized I/O calls.

This separate variant preserves the original bounded EXI parser/writer bytes.
It only assembles reads / divides writes using <=4MiB SDK stream operations.
Black Butterfly's existing codec and its qualified source files are unchanged.
"""
from collections.abc import Mapping
from .sdk import ExiArchiveCodec, ASHEN_ARCHIVE_CONFIG, fail

LIMIT=16*1024**2
CHUNK=4*1024**2


class NativeRead:
    def __init__(self,stream):
        self.stream=stream;pos=stream.tell();stream.seek(0,2);size=stream.tell();stream.seek(pos)
        if type(size) is not int or not 0<=size<=LIMIT:
            fail('limit','Ashen EXI native stream exceeds existing16MiB format bound')
        self.size=size

    def tell(self):return self.stream.tell()

    def seek(self,offset,whence=0):
        if type(offset) is not int or whence not in (0,1,2):fail('stream','Invalid EXI seek')
        target=offset+(self.tell() if whence==1 else self.size if whence==2 else 0)
        if not 0<=target<=self.size:fail('bounds','EXI seek outside captured native extent')
        return self.stream.seek(target)

    def read(self,size=-1):
        if type(size) is not int or size< -1:fail('stream','Invalid EXI binary read')
        if size==-1:size=self.size-self.tell()
        if not 0<=size<=LIMIT:fail('limit','EXI read exceeds finite native buffer')
        size=min(size,self.size-self.tell());result=bytearray()
        while len(result)<size:
            wanted=min(CHUNK,size-len(result));raw=self.stream.read(wanted)
            if type(raw) is not bytes or not 0<len(raw)<=wanted:
                fail('truncated','EXI source returned an invalid or truncated chunk')
            result.extend(raw)
        return bytes(result)


class NativeWrite:
    def __init__(self,stream):self.stream=stream
    def tell(self):return self.stream.tell()
    def write(self,raw):
        if type(raw) is not bytes or len(raw)>LIMIT:
            fail('limit','EXI write exceeds existing finite native buffer')
        for pos in range(0,len(raw),CHUNK):
            chunk=raw[pos:pos+CHUNK]
            if self.stream.write(chunk)!=len(chunk):fail('stream','EXI output rejected complete chunk')
        return len(raw)


class AshenStreamedArchive(ExiArchiveCodec):
    codec_id='vn_psychedelica_exi:ashen-streamed-pck'
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=ASHEN_ARCHIVE_CONFIG:
            fail('config','Select explicit Ashen EXI native-root variant')

    def inspect(self,source,config):return super().inspect(NativeRead(source),config)
    def read_member(self,source,index,key,output,config):
        return super().read_member(NativeRead(source),index,key,NativeWrite(output),config)
    def rebuild(self,source,index,replacements,output,config):
        return super().rebuild(NativeRead(source),index,replacements,NativeWrite(output),config)
