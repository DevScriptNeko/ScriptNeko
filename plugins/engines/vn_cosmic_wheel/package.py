# SPDX-License-Identifier: GPL-3.0-only
from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,NativePackageContext,FormatError
from .text import LANG,CONFIG,pack,split,CAP,Dialogue

ID='vn_cosmic_wheel:story'
def require(ok,why):
    if not ok:raise GameAssetError('cosmic',why)

def read(stream):
    stream.seek(0,2);size=stream.tell();stream.seek(0)
    require(0<size<=CAP,'Script file size outside limits')
    data=b''.join(stream.read(min(size-i,1048576)) for i in range(0,size,1048576))
    require(len(data)==size,'Truncated script source')
    return data

class Scripts:
    api_version=2
    codec_id=ID
    version='1.0.0'
    can_write=True
    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG,'Choose the 440-script package')
    def validate_context(self,config,*,context):
        self.validate_config(config)
        require(type(context)is NativePackageContext and context.source_locale=='en','Select English as the source language')
    def snapshot(self,sources,config,context):
        self.validate_context(config,context=context)
        require(isinstance(sources,Mapping) and len(sources)==441 and LANG in sources,'Supply the EN table and all native UTE files')
        data={};size=0
        for name,f in sources.items():
            require(type(name)is str and (name==LANG or name.endswith('.ute')),'Unexpected package member')
            raw=read(f)
            size+=len(raw);require(size<=CAP,'Text bundle is oversized')
            data[name]=raw
        try:envelope=pack(data)
        except FormatError as e:raise GameAssetError('format','Wrong source bundle')from e
        index=ArchiveIndex(ID,(ArchiveMember('script','English.ute',len(envelope)),),sha256(envelope).digest())
        return envelope,index
    def inspect(self,sources,config,*,context):
        return self.snapshot(sources,config,context)[1]
    def checked(self,sources,index,config,context):
        data,fresh=self.snapshot(sources,config,context)
        require(type(index)is ArchiveIndex and index==fresh and index.state==fresh.state,'Source bundle changed')
        return data
    @staticmethod
    def write(output,raw):
        require(output.seek(0,2)==0,'Expected empty output')
        for p in range(0,len(raw),1048576):
            b=raw[p:p+1048576]
            require(output.write(b)==len(b),'Incomplete output')
    def read_member(self,sources,index,key,output,config,*,context):
        require(key=='script','Unknown script member')
        self.write(output,self.checked(sources,index,config,context))
    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        before=self.checked(sources,index,config,context)
        require(isinstance(outputs,Mapping) and set(outputs)==set(sources)
                and isinstance(replacements,Mapping) and set(replacements)<={'script'},'Wrong output stream set')
        streams=[*sources.values(),*outputs.values(),*replacements.values()]
        require(len(set(map(id,streams)))==len(streams),'Aliased stream')
        try:
            expected=before
            if replacements:
                codec=Dialogue()
                old=codec.parse(before,config)
                new=codec.parse(read(replacements['script']),config)
                changes={n.key:n.source for n,o in zip(new.units,old.units) if n.source!=o.source}
                expected=codec.render(old,changes,config)
                require(expected==new.raw,'Replacement changed controls or speaker links')
            data=split(expected)
        except FormatError as exc:
            raise GameAssetError('format','Invalid replacement script')from exc
        require(set(data)==set(outputs),'Script identity changed')
        for name,b in data.items():self.write(outputs[name],b)
