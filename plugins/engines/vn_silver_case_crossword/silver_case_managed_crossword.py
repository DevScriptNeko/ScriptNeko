# SPDX-License-Identifier: GPL-3.0-only
"""Source-pinned Unity Mono display literals with independent locale operands."""

from collections.abc import Mapping
from hashlib import sha256
import json
from struct import pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext, Unit

from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.freeze import configuration
from plugins.vn_unity_container.silver_case_managed_routes import ROUTES as EXISTING_ROUTES
from . import par_background_geometry as crossword
ROUTES = EXISTING_ROUTES + crossword.ROUTES


CARRIER = 'TheSilverCase_Data/Managed/Assembly-CSharp.dll'
PACKAGE = 'vn_silver_case_crossword:managed-display'
FORMAT = 'vn_silver_case_crossword:managed-fields'
MEMBER = 'compiled-ui.silver-json'
CONFIG = {'variant':'silver-case-unity541p4-sha-bound-managed-ui-v1'}
STOCK_SHA = '4b4d767c52718f08a47390c397a7a9d241654283a44bc9912283e81a345aef00'
STOCK_SIZE = 2_744_320
HEADER = 512
SECTION_AT = 496
OLD_IMAGE = 2_768_896
META_DIR = 620
META = 1_518_836
HEAP = META+840_524
ACTIVE = 336_993
STREAMS = ((32,112,649872),(44,649984,190540),(64,840524,336996),(76,1177520,46196),(92,1223716,16))
RAW_PTRS = ((396,512),(436,2742784),(476,2743808))
LOCALES = {lang:tuple(key for key,branch,_,_ in ROUTES if branch in (lang,'shared')) for lang in ('en','ja')}
FIELD_SET = frozenset(key for key,_,_,_ in ROUTES)
MAX_NATIVE = STOCK_SIZE+2*1024*1024
MAX_JSON = 512*1024


def require(condition, message):
    if not condition:
        raise GameAssetError('silver_case_managed_display',message)


def align(value, boundary):
    return (value+boundary-1)//boundary*boundary


def decode_string(raw, heap, index, extent):
    require(0 < index < extent,'Silver Case UI token is outside its heap')
    start = heap+index
    head = raw[start]
    if head < 0x80:
        length, width = head,1
    else:
        require(head < 0xc0 and index+1 < extent,'Silver Case UI token length is invalid')
        length,width = ((head&0x3f)<<8)|raw[start+1],2
    end = start+width+length
    require(3 <= length <= 1025 and length % 2 == 1 and end <= heap+extent,'Silver Case UI string exceeds its heap')
    try:
        return raw[start+width:end-1].decode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('silver_case_managed_display','Invalid Silver Case UI Unicode') from exc


def encode_string(text):
    require(type(text) is str and 1 <= len(text) <= 512 and all(ord(c) >= 32 or c in '\n\t' for c in text),
            'Use 1 to 512 UTF-16 units without unsupported controls')
    try:
        raw = text.encode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('silver_case_managed_display','Invalid Silver Case UI Unicode') from exc
    length = len(raw)+1
    require(length <= 1025,'Silver Case UI string exceeds 512 UTF-16 units')
    special = frozenset(range(1,9)) | frozenset(range(14,32)) | {39,45,127}
    prefix = bytes((length,)) if length < 128 else bytes((0x80|(length>>8), length&255))
    flag = any(high or low in special for low,high in zip(raw[::2],raw[1::2],strict=True))
    return prefix+raw+bytes((flag,))


def stock_values(stock):
    require(len(stock)==STOCK_SIZE and sha256(stock).hexdigest()==STOCK_SHA,'Silver Case stock assembly fingerprint changed')
    return {key:decode_string(stock,HEAP,index,ACTIVE) for key,_,_,index in ROUTES}


def emit(stock, values, previous):
    require(values.keys()==FIELD_SET,'Expected all Silver Case display routes')
    crossword.validate_crosswords(values)
    if values == previous:
        return stock
    heap = bytearray(stock[HEAP:HEAP+ACTIVE])
    result = bytearray(stock[:HEADER]+bytes(HEADER)+stock[HEADER:])
    for key,_,at,_ in ROUTES:
        if values[key] == previous[key]:
            continue
        pack_into('<I',result,at+HEADER,0x70000000|len(heap))
        heap.extend(encode_string(values[key]))
    heap.extend(bytes(align(len(heap),4)-len(heap)))
    meta = bytearray(stock[META:META+STREAMS[0][1]])
    for header,offset,size in STREAMS:
        at = align(len(meta),4)
        meta.extend(bytes(at-len(meta)))
        blob = heap if header==64 else stock[META+offset:META+offset+size]
        pack_into('<II',meta,header,at,len(blob))
        meta.extend(blob)
    extent = align(len(meta),HEADER)
    pack_into('<H',result,134,4)
    pack_into('<I',result,160,1024+extent)
    pack_into('<II',result,208,OLD_IMAGE+align(len(meta),8192),2*HEADER)
    for offset,pointer in RAW_PTRS:
        pack_into('<I',result,offset,pointer+HEADER)
    pack_into('<8s6I2HI',result,SECTION_AT,b'.sntext\0',len(meta),OLD_IMAGE,extent,len(result),0,0,0,0,0x40000040)
    pack_into('<II',result,META_DIR+HEADER,OLD_IMAGE,len(meta))
    return bytes(result)+meta+bytes(extent-len(meta))


def inspect_native(raw):
    if len(raw) == STOCK_SIZE:
        return raw,stock_values(raw)
    start = STOCK_SIZE+HEADER
    require(start+1_223_732 < len(raw) <= MAX_NATIVE,'Silver Case managed copy is outside its size bound')
    stock = bytearray(raw[:HEADER]+raw[2*HEADER:start])
    stock[SECTION_AT:HEADER] = bytes(HEADER-SECTION_AT)
    pack_into('<H',stock,134,3)
    pack_into('<I',stock,160,1024)
    pack_into('<II',stock,208,OLD_IMAGE,HEADER)
    for offset,pointer in RAW_PTRS:
        pack_into('<I',stock,offset,pointer)
    pack_into('<II',stock,META_DIR,1_526_516,1_223_732)
    for _,_,offset,index in ROUTES:
        pack_into('<I',stock,offset,0x70000000|index)
    stock = bytes(stock)
    previous = stock_values(stock)
    relative, extent = unpack_from('<II',raw,start+64)
    require(relative==840_524 and ACTIVE < extent <= ACTIVE+len(ROUTES)*1028+4 and start+relative+extent <= len(raw),
            'Silver Case managed copy has an invalid string heap')
    values = {}
    for key,_,offset,index in ROUTES:
        token, = unpack_from('<I',raw,offset+HEADER)
        if token == 0x70000000|index:
            values[key] = previous[key]
            continue
        require(token >> 24 == 0x70 and token&0xffffff >= ACTIVE,'Silver Case UI token does not refer to an owned string')
        values[key] = decode_string(raw,start+relative,token&0xffffff,extent)
    require(emit(stock,values,previous)==raw,'Silver Case managed copy changed outside qualified UI fields')
    return stock,values


def validate(config):
    require(configuration(config)==CONFIG,'Select the exact Silver Case managed UI edition')


def payload(values):
    return json.dumps(values,ensure_ascii=False,separators=(',',':')).encode('utf8')


def read_payload(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_JSON,'Silver Case UI JSON exceeds its bound')
    try:
        values = json.loads(raw.decode('utf8'))
        require(type(values) is dict and all(type(text) is str for text in values.values())
                and any(tuple(values)==fields for fields in LOCALES.values()) and payload(values)==raw,
                'Silver Case UI document is outside the selected locale routes')
    except (ValueError,UnicodeError,RecursionError) as exc:
        raise GameAssetError('silver_case_managed_display','Invalid Silver Case UI JSON') from exc
    crossword.validate_crosswords(values)
    return values


class SilverCaseManagedFormat:
    api_version,version,format_id = 1,'1.0.0',FORMAT
    validate_config = staticmethod(validate)

    def parse(self,raw,config):
        try:
            validate(config)
            return Document(FORMAT,raw,tuple(Unit(key,text) for key,text in read_payload(raw).items()),None)
        except GameAssetError as exc:
            raise FormatError('silver_case_managed_display',str(exc)) from exc

    def render(self,document,translations,config):
        verified = self.parse(document.raw,config)
        values = {unit.key:unit.source for unit in verified.units}
        try:
            require(document==verified and isinstance(translations,Mapping) and translations.keys()<=values.keys(),
                    'Silver Case UI edits do not match this document')
            for key,text in translations.items():
                if text != values[key]:
                    encode_string(text)
                    values[key] = text
            crossword.validate_crosswords(values)
            return payload(values)
        except GameAssetError as exc:
            raise FormatError('silver_case_managed_display',str(exc)) from exc


class SilverCaseManagedPackage:
    api_version,version,can_write,codec_id = 2,'1.0.0',True,PACKAGE
    validate_config = staticmethod(validate)

    def validate_context(self,config,*,context):
        validate(config)
        require(type(context) is NativePackageContext and context.source_locale in LOCALES,
                'Silver Case managed UI supports English or Japanese sources')

    def snapshot(self,sources,config,context):
        self.validate_context(config,context=context)
        require(set(sources)=={CARRIER},'Expected the single Silver Case managed assembly')
        stream = sources[CARRIER]
        stream.seek(0)
        raw = stream.read(MAX_NATIVE+1)
        stock,values = inspect_native(raw)
        selected = {key:values[key] for key in LOCALES[context.source_locale]}
        rendered = payload(selected)
        index = ArchiveIndex(PACKAGE,(ArchiveMember('display',MEMBER,len(rendered)),),
                             (sha256(raw).digest(),context.source_locale,context.target_locale))
        return raw,stock,values,rendered,index

    def inspect(self,sources,config,*,context):
        return self.snapshot(sources,config,context)[-1]

    def read_member(self,sources,index,member_key,output,config,*,context):
        _,_,_,rendered,current = self.snapshot(sources,config,context)
        require(index==current and index.state==current.state and member_key=='display' and not _aliases(sources[CARRIER],output),
                'Silver Case UI read snapshot changed')
        _write(output,rendered)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        raw,stock,values,_,current = self.snapshot(sources,config,context)
        require(set(outputs)=={CARRIER},'Expected the Silver Case managed output')
        source,output = sources[CARRIER],outputs[CARRIER]
        require(index==current and index.state==current.state and not _aliases(source,output) and _size(output)==0
                and isinstance(replacements,Mapping) and replacements.keys()<={'display'},'Silver Case UI rebuild snapshot changed')
        if not replacements:
            _write(output,raw)
            return
        stream = replacements['display']
        require(not _aliases(stream,source) and not _aliases(stream,output),'Silver Case UI replacement aliases an archive stream')
        stream.seek(0)
        updated = read_payload(stream.read(MAX_JSON+1))
        require(tuple(updated)==LOCALES[context.source_locale],'Silver Case UI replacement targets a different source language')
        values.update(updated)
        changed = emit(stock,values,stock_values(stock))
        require(self.snapshot(sources,config,context)[0]==raw,'Silver Case assembly changed during rebuild')
        _write(output,changed)
