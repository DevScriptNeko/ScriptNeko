# SPDX-License-Identifier: GPL-3.0-only
"""Common native transport for pinned WEE HD assemblies with 512-byte PE headers."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
from struct import pack_into,unpack_from

from plugins.vn_unity_container.archive import _aliases,_size,_write
from scriptneko.sdk import ArchiveIndex,ArchiveMember,Document,FormatError,NativePackageContext,Unit

from .wee2_backlog_primitives import active_extent,align,key,new_string,payload,require,user_text


HEADER = 512
SECTION_SLOT = 496
PE_SECTION_COUNT,PE_INITIALIZED,PE_IMAGE_SIZE,PE_HEADERS_SIZE = 134,160,208,212
SECTION_ALIGN = 8192
LIMIT = 2*1024**2
MAX_JSON = 256*1024
MEMBER = 'backlog-names.json'
LOCALES = {'en':'international','fr':'international','ja':'ja'}


@dataclass(frozen=True)
class BacklogEdition:
    episode: int
    stock_sha256: str
    routes_sha256: str
    size: int
    cli_offset: int
    metadata_offset: int
    metadata_rva: int
    metadata_size: int
    appended_rva: int
    raw_pointers: tuple
    route_pairs: dict

    @property
    def file(self):
        return f'WEE{self.episode} HD/WEE{self.episode}_Data/Managed/Assembly-CSharp.dll'

    @property
    def config(self):
        return {'edition':f'wee{self.episode}-hd-backlog-display-1'}

    @property
    def package_id(self):
        return f'vn_wee_backlog:wee{self.episode}-managed-assembly-package'

    @property
    def format_id(self):
        return f'vn_wee_backlog:wee{self.episode}-labels'

    def routes(self):
        encoded = json.dumps(self.route_pairs,sort_keys=True,separators=(',',':')).encode()
        require(sha256(encoded).hexdigest()==self.routes_sha256,'The reviewed backlog route positions changed')
        result = {}
        for branch,pairs in self.route_pairs.items():
            routes = {}
            for offset,token in pairs:
                routes.setdefault(token,[]).append(offset)
            result[branch] = dict(sorted(routes.items()))
        return result


def string_stream(metadata):
    require(len(metadata)>=96 and metadata[:4]==b'BSJB','Invalid CLR metadata')
    version,=unpack_from('<I',metadata,12)
    require(4<=version<=32 and version%4==0,'Invalid CLR metadata version extent')
    at=20+version
    require(unpack_from('<HH',metadata,at-4)==(0,5),'Unexpected CLR metadata stream count')
    for _ in range(5):
        start,size=unpack_from('<II',metadata,at)
        end=metadata.find(b'\0',at+8,at+24)
        require(end>=at+8 and 0<start<len(metadata) and start+size<=len(metadata),'Invalid CLR metadata stream')
        if metadata[at+8:end]==b'#US':
            return at,metadata[start:start+size]
        at=align(end+1,4)
    require(False,'Missing CLR backlog user string heap')


def extracted(metadata,table):
    _,heap=string_stream(metadata)
    return {key(token):user_text(heap,token&0xffffff) for token in table}


def emit(edition,stock,values,table):
    metadata=bytearray(stock[edition.metadata_offset:edition.metadata_offset+edition.metadata_size])
    before=extracted(metadata,table)
    require(values.keys()==before.keys(),'Native backlog keys changed')
    selection=[token for token in table if values[key(token)]!=before[key(token)]]
    if not selection:
        return stock
    header,heap=string_stream(metadata)
    extended=bytearray(heap[:active_extent(heap)])
    prefix=bytearray(stock[:HEADER]+bytes(HEADER)+stock[HEADER:])
    for token in selection:
        replacement=0x70000000|len(extended)
        require(len(extended)<0x1000000,'Backlog display token exceeds the native heap')
        extended.extend(new_string(values[key(token)]))
        for offset in table[token]:
            pack_into('<I',prefix,offset+HEADER,replacement)
    extended.extend(bytes(align(len(extended),4)-len(extended)))
    pack_into('<II',metadata,header,edition.metadata_size,len(extended))
    metadata.extend(extended)
    extent=align(len(metadata),HEADER)
    require(len(prefix)+extent<=LIMIT,'Backlog display output exceeds the native size bound')
    initialized,=unpack_from('<I',stock,PE_INITIALIZED)
    pack_into('<8s6I2HI',prefix,SECTION_SLOT,b'.sntext\0',len(metadata),edition.appended_rva,
              extent,len(prefix),0,0,0,0,0x40000040)
    pack_into('<H',prefix,PE_SECTION_COUNT,4)
    for offset,original in edition.raw_pointers:
        pack_into('<I',prefix,offset,original+HEADER)
    pack_into('<I',prefix,PE_INITIALIZED,initialized+extent)
    pack_into('<I',prefix,PE_HEADERS_SIZE,2*HEADER)
    pack_into('<I',prefix,PE_IMAGE_SIZE,edition.appended_rva+align(len(metadata),SECTION_ALIGN))
    pack_into('<II',prefix,edition.cli_offset+HEADER+8,edition.appended_rva,len(metadata))
    return bytes(prefix)+metadata+bytes(extent-len(metadata))


def inspect(edition,raw,branch):
    tables=edition.routes()
    table=tables[branch]
    if len(raw)==edition.size:
        require(sha256(raw).hexdigest()==edition.stock_sha256,'Wrong installed WEE assembly')
        metadata=raw[edition.metadata_offset:edition.metadata_offset+edition.metadata_size]
        return raw,extracted(metadata,table),table
    start=edition.size+HEADER
    require(start+edition.metadata_size<len(raw)<=LIMIT,'WEE assembly exceeds the qualified extent')
    stock=bytearray(raw[:HEADER]+raw[2*HEADER:start])
    stock[SECTION_SLOT:HEADER]=bytes(HEADER-SECTION_SLOT)
    pack_into('<H',stock,PE_SECTION_COUNT,3)
    for offset,original in edition.raw_pointers:
        pack_into('<I',stock,offset,original)
    initialized,=unpack_from('<I',raw,PE_INITIALIZED)
    extent=len(raw)-start
    require(initialized>=extent,'Invalid section initializer')
    pack_into('<I',stock,PE_INITIALIZED,initialized-extent)
    pack_into('<I',stock,PE_HEADERS_SIZE,HEADER)
    pack_into('<I',stock,PE_IMAGE_SIZE,edition.appended_rva)
    pack_into('<II',stock,edition.cli_offset+8,edition.metadata_rva,edition.metadata_size)
    for all_routes in tables.values():
        for token,positions in all_routes.items():
            for offset in positions:
                pack_into('<I',stock,offset,token)
    stock=bytes(stock)
    require(sha256(stock).hexdigest()==edition.stock_sha256,'Display modification changes unqualified stock bytes')
    metadata=stock[edition.metadata_offset:edition.metadata_offset+edition.metadata_size]
    values=extracted(metadata,table)
    rva,length=unpack_from('<II',raw,edition.cli_offset+HEADER+8)
    require(rva==edition.appended_rva and edition.metadata_size<length<=extent,'Wrong relocated CLI metadata')
    _,heap=string_stream(raw[start:start+length])
    for token,positions in table.items():
        references={unpack_from('<I',raw,at+HEADER)[0] for at in positions}
        require(len(references)==1,'Repeated backlog display return aliases disagree')
        revised,=references
        require(revised>>24==0x70,'Display alias is not a string reference')
        if revised!=token:
            values[key(token)]=user_text(heap,revised&0xffffff)
    require(emit(edition,stock,values,table)==raw,'Edited assembly contains display changes outside its language branch')
    return stock,values,table


def fields(raw,tables):
    require(type(raw) is bytes and len(raw)<=MAX_JSON,'Backlog document exceeds its byte limit')
    values=json.loads(raw)
    require(type(values) is dict and any(values.keys()=={key(token) for token in table} for table in tables)
            and all(isinstance(value,str) for value in values.values()),'Unexpected backlog display field keys')
    return values


class BacklogFields:
    api_version,version=1,'1.0.0'

    def __init__(self,edition):
        self.edition=edition
        self.format_id=edition.format_id

    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==self.edition.config,'Choose the exact WEE backlog profile')

    def parse(self,raw,config):
        from scriptneko.sdk import GameAssetError
        try:
            self.validate_config(config)
            values=fields(raw,self.edition.routes().values())
            return Document(self.format_id,raw,tuple(Unit(name,value) for name,value in values.items()),None)
        except (GameAssetError,ValueError) as error:
            raise FormatError('wee_backlog',str(error)) from error

    def render(self,document,translations,config):
        from scriptneko.sdk import GameAssetError
        values={unit.key:unit.source for unit in self.parse(document.raw,config).units}
        try:
            require(isinstance(translations,Mapping) and translations.keys()<=values.keys(),'Unknown display field')
            for name,value in translations.items():
                if value!=values[name]:
                    new_string(value)
                    values[name]=value
            return payload(values)
        except GameAssetError as error:
            raise FormatError('wee_backlog',str(error)) from error


class BacklogAssembly:
    api_version,version,can_write=2,'1.0.0',True

    def __init__(self,edition):
        self.edition=edition
        self.codec_id=edition.package_id

    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==self.edition.config,'Choose the exact WEE backlog profile')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        require(type(context) is NativePackageContext and context.source_locale in LOCALES,
                'Select a supported source language en, fr, or ja')

    def snapshot(self,sources,config,context):
        self.validate_context(config,context=context)
        require(isinstance(sources,Mapping) and sources.keys()=={self.edition.file},'Expected the exact assembly source')
        source=sources[self.edition.file]
        source.seek(0)
        raw=source.read(LIMIT+1)
        stock,values,table=inspect(self.edition,raw,LOCALES[context.source_locale])
        rendered=payload(values)
        fingerprint=(sha256(raw).digest(),context.source_locale,context.target_locale)
        index=ArchiveIndex(self.codec_id,(ArchiveMember('names',MEMBER,len(rendered)),),fingerprint)
        return raw,stock,table,rendered,index

    def inspect(self,sources,config,*,context):
        return self.snapshot(sources,config,context)[-1]

    def read_member(self,sources,index,member_key,output,config,*,context):
        _,_,_,rendered,current=self.snapshot(sources,config,context)
        require(not _aliases(sources[self.edition.file],output) and index==current and index.state==current.state
                and member_key=='names','Native backlog read snapshot changed')
        _write(output,rendered)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        from scriptneko.sdk import GameAssetError
        raw,stock,table,_,current=self.snapshot(sources,config,context)
        require(isinstance(outputs,Mapping) and outputs.keys()=={self.edition.file},'Expected one rebuilt assembly output')
        source,output=sources[self.edition.file],outputs[self.edition.file]
        require(not _aliases(source,output) and _size(output)==0 and index==current and index.state==current.state
                and isinstance(replacements,Mapping) and set(replacements)<={'names'},'Native backlog rebuild snapshot changed')
        if not replacements:
            _write(output,raw)
            return
        stream=replacements['names']
        require(not _aliases(stream,source) and not _aliases(stream,output),'Backlog replacement aliases a native stream')
        stream.seek(0)
        try:
            result=emit(self.edition,stock,fields(stream.read(MAX_JSON+1),(table,)),table)
        except ValueError as error:
            raise GameAssetError('wee_backlog','Invalid backlog name JSON') from error
        require(self.snapshot(sources,config,context)[0]==raw,'Native assembly changed during display rebuild')
        _write(output,result)
