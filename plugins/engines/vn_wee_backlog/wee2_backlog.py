# SPDX-License-Identifier: GPL-3.0-only
"""Pinned display-only route for the unsigned WEE2 HD managed PE."""

from collections.abc import Mapping
from hashlib import sha256
import json
from struct import pack_into,unpack_from

from scriptneko.sdk import ArchiveIndex,ArchiveMember,Document,FormatError,GameAssetError,NativePackageContext,Unit
from plugins.vn_unity_container.archive import _aliases,_size,_write
from .wee2_backlog_primitives import active_extent,align,key,new_string,payload,user_text
from .wee2_backlog_routes import RETURN_OPERANDS,SOURCE_SHA256


FORMAT='vn_wee_backlog:wee2-labels'
ARCHIVE='vn_wee_backlog:wee2-managed-assembly-package'
MEMBER='backlog-names.json'
CONFIG={'edition':'wee2-hd-backlog-display-1'}
ROUTE_SHA='68dd38a5ac0b54a90a9bd295c800ff5e49af82f798b2851dc39a831dce02b714'
STOCK_SHA='c923f77e853b623824b2f2545eaaa1646d753a83e50075ab62201c977b68773f'
FILE='WEE2 HD/WEE2_Data/Managed/Assembly-CSharp.dll'
LOCALES={'ja':'ja','en':'international','fr':'international'}
SIZE=713728
SHIFT=512
CLI=520
METADATA=340380
METADATA_RVA,METADATA_SIZE=348060,371304
NEW_RVA=737280
SECTION_SLOT=496
SECTION_COUNT,INITIALIZED,IMAGE_SIZE,HEADER_SIZE=134,160,208,212
RAW_POINTERS=((396,512),(436,712192),(476,713216))
LIMIT=2*1024**2
MAX_JSON=256*1024


def require(condition,message):
    if not condition:
        raise GameAssetError('wee_backlog',message)


def route_table():
    table_sha=sha256(json.dumps(RETURN_OPERANDS,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    require(table_sha==ROUTE_SHA and SOURCE_SHA256==STOCK_SHA,'WEE2 curated name route table changed')
    result={}
    for branch,sites in RETURN_OPERANDS.items():
        table={}
        for offset,token in sites:
            table.setdefault(token,[]).append(offset)
        result[branch]=dict(sorted(table.items()))
    return result


def validate(config):
    require(isinstance(config,Mapping) and dict(config)==CONFIG,'Select the exact WEE2 HD backlog display route')


def string_stream(metadata):
    require(len(metadata)>=METADATA_SIZE and metadata[:4]==b'BSJB','Invalid WEE2 CLR metadata')
    version,=unpack_from('<I',metadata,12)
    require(4<=version<=32 and version%4==0,'Invalid WEE2 metadata version extent')
    at=20+version
    require(unpack_from('<HH',metadata,at-4)==(0,5),'Unexpected WEE2 metadata stream count')
    for _ in range(5):
        start,size=unpack_from('<II',metadata,at)
        end=metadata.find(b'\0',at+8,at+24)
        require(end>=at+8 and 0<start<len(metadata) and start+size<=len(metadata),'Invalid WEE2 metadata stream')
        if metadata[at+8:end]==b'#US':
            return at,metadata[start:start+size]
        at=align(end+1,4)
    raise GameAssetError('wee_backlog','Missing WEE2 name heap')


def extracted(stock,table):
    _,heap=string_stream(stock[METADATA:METADATA+METADATA_SIZE])
    return {key(token):user_text(heap,token&0xffffff) for token in table}


def display_string(value):
    try:
        return new_string(value)
    except GameAssetError as error:
        raise GameAssetError('wee_backlog','Use 1 to 512 printable UTF-16 units for a WEE2 display name') from error


def emit(stock,values,table):
    before=extracted(stock,table)
    require(values.keys()==before.keys(),'WEE2 stable display-name keys changed')
    selection=[token for token in table if values[key(token)]!=before[key(token)]]
    if not selection:
        return stock
    metadata=bytearray(stock[METADATA:METADATA+METADATA_SIZE])
    header,heap=string_stream(metadata)
    extended=bytearray(heap[:active_extent(heap)])
    prefix=bytearray(stock[:SHIFT]+bytes(SHIFT)+stock[SHIFT:])
    for token in selection:
        replacement=0x70000000|len(extended)
        require(len(extended)<0x1000000,'WEE2 display token exceeds the native heap')
        extended.extend(display_string(values[key(token)]))
        for at in table[token]:
            pack_into('<I',prefix,at+SHIFT,replacement)
    extended.extend(bytes(align(len(extended),4)-len(extended)))
    pack_into('<II',metadata,header,METADATA_SIZE,len(extended))
    metadata.extend(extended)
    extent=align(len(metadata),SHIFT)
    require(SIZE+SHIFT+extent<=LIMIT,'WEE2 display output exceeds its bounded extent')
    initialized,=unpack_from('<I',stock,INITIALIZED)
    pack_into('<8s6I2HI',prefix,SECTION_SLOT,b'.sntext\0',len(metadata),NEW_RVA,extent,SIZE+SHIFT,0,0,0,0,0x40000040)
    pack_into('<H',prefix,SECTION_COUNT,4)
    for at,original in RAW_POINTERS:
        pack_into('<I',prefix,at,original+SHIFT)
    pack_into('<I',prefix,INITIALIZED,initialized+extent)
    pack_into('<I',prefix,HEADER_SIZE,2*SHIFT)
    pack_into('<I',prefix,IMAGE_SIZE,NEW_RVA+align(len(metadata),8192))
    pack_into('<II',prefix,CLI+SHIFT+8,NEW_RVA,len(metadata))
    return bytes(prefix)+metadata+bytes(extent-len(metadata))


def inspect(raw,branch):
    tables=route_table()
    table=tables[branch]
    if len(raw)==SIZE:
        require(sha256(raw).hexdigest()==STOCK_SHA,'Wrong WEE2 installed assembly')
        return raw,extracted(raw,table),table
    start=SIZE+SHIFT
    require(start+METADATA_SIZE<len(raw)<=LIMIT,'WEE2 assembly exceeds the qualified extent')
    stock=bytearray(raw[:SHIFT]+raw[2*SHIFT:start])
    stock[SECTION_SLOT:SHIFT]=bytes(SHIFT-SECTION_SLOT)
    pack_into('<H',stock,SECTION_COUNT,3)
    for at,original in RAW_POINTERS:
        pack_into('<I',stock,at,original)
    initialized,=unpack_from('<I',raw,INITIALIZED)
    extent=len(raw)-start
    require(initialized>=extent,'Invalid WEE2 section initializer')
    pack_into('<I',stock,INITIALIZED,initialized-extent)
    pack_into('<I',stock,HEADER_SIZE,SHIFT)
    pack_into('<I',stock,IMAGE_SIZE,NEW_RVA)
    pack_into('<II',stock,CLI+8,METADATA_RVA,METADATA_SIZE)
    for all_routes in tables.values():
        for token,positions in all_routes.items():
            for at in positions:
                pack_into('<I',stock,at,token)
    stock=bytes(stock)
    require(sha256(stock).hexdigest()==STOCK_SHA,'WEE2 payload differs outside its pinned original bytes')
    values=extracted(stock,table)
    rva,length=unpack_from('<II',raw,CLI+SHIFT+8)
    require(rva==NEW_RVA and METADATA_SIZE<length<=extent,'Wrong WEE2 relocated CLI metadata')
    _,heap=string_stream(raw[start:start+length])
    for token,positions in table.items():
        references={unpack_from('<I',raw,at+SHIFT)[0] for at in positions}
        require(len(references)==1,'Repeated WEE2 display aliases disagree')
        revised,=references
        require(revised>>24==0x70,'WEE2 native display alias is not a string token')
        if revised!=token:
            values[key(token)]=user_text(heap,revised&0xffffff)
    require(emit(stock,values,table)==raw,'Edited WEE2 assembly contains out-of-scope bytes')
    return stock,values,table


def fields(raw,table=None):
    require(type(raw) is bytes and len(raw)<=MAX_JSON,'WEE2 name JSON exceeds its byte limit')
    values=json.loads(raw)
    tables=(table,) if table is not None else route_table().values()
    require(type(values) is dict and any(values.keys()=={key(token) for token in tests} for tests in tables)
            and all(isinstance(value,str) for value in values.values()),'Unexpected WEE2 display names or stable keys')
    return values


class Wee2BacklogFormat:
    api_version,version,format_id=1,'1.0.0',FORMAT
    validate_config=staticmethod(validate)

    def parse(self,raw,config):
        try:
            validate(config)
            values=fields(raw)
            return Document(FORMAT,raw,tuple(Unit(name,value) for name,value in values.items()),None)
        except (GameAssetError,ValueError) as error:
            raise FormatError('wee_backlog',str(error)) from error

    def render(self,document,translations,config):
        values={unit.key:unit.source for unit in self.parse(document.raw,config).units}
        try:
            require(isinstance(translations,Mapping) and translations.keys()<=values.keys(),'Unknown WEE2 display key')
            for name,value in translations.items():
                if value!=values[name]:
                    display_string(value)
                    values[name]=value
            return payload(values)
        except GameAssetError as error:
            raise FormatError('wee_backlog',str(error)) from error


class Wee2BacklogPackage:
    api_version,version,can_write,codec_id=2,'1.0.0',True,ARCHIVE
    validate_config=staticmethod(validate)

    def validate_context(self,config,*,context):
        validate(config)
        require(type(context) is NativePackageContext and context.source_locale in LOCALES,
                'Select the exact WEE2 source locale en, fr, or ja')

    def snapshot(self,sources,config,context):
        self.validate_context(config,context=context)
        require(isinstance(sources,Mapping) and sources.keys()=={FILE},'WEE2 package requires its exact managed assembly')
        source=sources[FILE]
        source.seek(0)
        raw=source.read(LIMIT+1)
        stock,values,table=inspect(raw,LOCALES[context.source_locale])
        rendered=payload(values)
        fingerprint=(sha256(raw).digest(),context.source_locale,context.target_locale)
        index=ArchiveIndex(ARCHIVE,(ArchiveMember('names',MEMBER,len(rendered)),),fingerprint)
        return raw,stock,table,rendered,index

    def inspect(self,sources,config,*,context):
        return self.snapshot(sources,config,context)[-1]

    def read_member(self,sources,index,member_key,output,config,*,context):
        _,_,_,rendered,current=self.snapshot(sources,config,context)
        require(not _aliases(sources[FILE],output) and index==current and index.state==current.state and member_key=='names',
                'WEE2 read source or locale snapshot changed')
        _write(output,rendered)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        raw,stock,table,_,current=self.snapshot(sources,config,context)
        require(isinstance(outputs,Mapping) and outputs.keys()=={FILE},'WEE2 package requires exactly one assembly output')
        source,output=sources[FILE],outputs[FILE]
        require(not _aliases(source,output) and _size(output)==0 and index==current and index.state==current.state
                and isinstance(replacements,Mapping) and set(replacements)<={'names'},'WEE2 rebuild snapshot changed')
        if not replacements:
            _write(output,raw)
            return
        stream=replacements['names']
        require(not _aliases(stream,source) and not _aliases(stream,output),'WEE2 replacement aliases a native stream')
        stream.seek(0)
        try:
            result=emit(stock,fields(stream.read(MAX_JSON+1),table),table)
        except ValueError as error:
            raise GameAssetError('wee_backlog','Invalid WEE2 name JSON') from error
        require(self.snapshot(sources,config,context)[0]==raw,'WEE2 source changed during native rebuild')
        _write(output,result)
