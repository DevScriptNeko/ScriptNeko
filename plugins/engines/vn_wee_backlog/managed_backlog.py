# SPDX-License-Identifier: GPL-3.0-only
"""Exact display-only name projection for the unsigned WEE1 HD managed PE."""

from collections.abc import Mapping
from hashlib import sha256
import json
from struct import pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext, Unit
from plugins.vn_unity_container.archive import _aliases, _size, _write

from .wee1_backlog_routes import RETURN_OPERANDS, SOURCE_BRANCH, STOCK_SHA256


FORMAT = 'vn_wee_backlog:labels'
PACKAGE = 'vn_wee_backlog:managed-assembly-package'
MEMBER = 'backlog-names.json'
CARRIER = 'WEE1 HD/WEE1_Data/Managed/Assembly-CSharp.dll'
CONFIG = {'edition':'wee1-hd-backlog-display-1'}
SIZE = 737280
METADATA = 338552
META_SIZE = 387184
META_RVA = 345720
SECTION_TABLE_SLOT = 536
NEW_RVA = 770048
CLI_POINTERS = 1040
PE_SECTION_COUNT = 134
PE_INITIALIZED = 160
PE_IMAGE_SIZE = 208
MAX_JSON = 256*1024
MAX_NATIVE = 2*1024**2


def require(condition, message):
    if not condition:
        raise GameAssetError('wee_backlog',message)


def align(value, boundary):
    return (value + boundary - 1) // boundary * boundary


def compressed_length(raw, offset):
    lead = raw[offset]
    if lead < 0x80:
        return lead,1
    if lead < 0xc0 and offset+2 <= len(raw):
        return ((lead&0x3f)<<8)|raw[offset+1],2
    if lead < 0xe0 and offset+4 <= len(raw):
        return ((lead&0x1f)<<24)|int.from_bytes(raw[offset+1:offset+4],'big'),4
    raise GameAssetError('wee_backlog','Invalid WEE1 user string length')


def user_text(heap, offset):
    require(0 < offset < len(heap),'WEE1 display token is outside the native string heap')
    count,width = compressed_length(heap,offset)
    stop = offset+width+count
    require(count >= 1 and count%2 and stop<=len(heap),'Invalid WEE1 native UTF-16 length')
    try:
        return heap[offset+width:stop-1].decode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('wee_backlog','Invalid WEE1 native UTF-16') from exc


def new_string(text):
    require(type(text) is str and all(ord(letter)>=32 for letter in text),'WEE1 display names must be printable')
    try:
        utf16 = text.encode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('wee_backlog','Use well-formed Unicode for WEE1 display names') from exc
    count = len(utf16)+1
    require(3 <= count <= 1025,'Use 1 to 512 UTF-16 units for a WEE1 display name')
    special = frozenset(range(1,9)) | frozenset(range(14,32)) | {39,45,127}
    flag = any(high or low in special for low,high in zip(utf16[::2],utf16[1::2],strict=True))
    prefix = bytes((count,)) if count < 128 else bytes((0x80 | count >> 8,count&255))
    return prefix+utf16+bytes((flag,))


def string_stream(metadata):
    require(len(metadata)>=META_SIZE and metadata[:4]==b'BSJB','Wrong WEE1 CLR metadata')
    version_len, = unpack_from('<I',metadata,12)
    require(4 <= version_len <= 32 and version_len%4==0,'Invalid WEE1 metadata version extent')
    at = 20+version_len
    require(unpack_from('<HH',metadata,at-4)==(0,5),'Wrong WEE1 metadata stream count')
    for _ in range(5):
        where,size = unpack_from('<II',metadata,at)
        end = metadata.find(b'\0',at+8,at+24)
        require(end >= at+8 and 0 < where < len(metadata) and where+size<=len(metadata),
                'Invalid WEE1 metadata stream')
        if metadata[at+8:end]==b'#US':
            return at,metadata[where:where+size]
        at = align(end+1,4)
    raise GameAssetError('wee_backlog','Missing WEE1 display heap')


def active_extent(heap):
    require(heap[:1]==b'\0','Missing WEE1 heap sentinel')
    offset = 1
    while offset < len(heap) and heap[offset]:
        count,width = compressed_length(heap,offset)
        require(count%2==1 and offset+width+count<=len(heap),'Invalid WEE1 native string extent')
        offset += width+count
    require(len(heap)-offset <= 3 and not any(heap[offset:]),'Invalid WEE1 alignment padding')
    return offset


def key(token):
    return f'backlog-{token&0xffffff:06x}'


def extract(raw, table):
    _,heap = string_stream(raw[METADATA:METADATA+META_SIZE])
    return {key(token):user_text(heap,token&0xffffff) for token in table}


def emit(stock, values, table):
    previous = extract(stock,table)
    require(values.keys() == previous.keys(),'WEE1 native display document changed its stable keys')
    selected = [token for token in table if values[key(token)] != previous[key(token)]]
    if not selected:
        return stock
    metadata = bytearray(stock[METADATA:METADATA+META_SIZE])
    header,heap = string_stream(metadata)
    extended = bytearray(heap[:active_extent(heap)])
    prefix = bytearray(stock)
    for token in selected:
        new = 0x70000000 | len(extended)
        extended.extend(new_string(values[key(token)]))
        for at in table[token]:
            pack_into('<I',prefix,at,new)
    extended.extend(bytes(align(len(extended),4)-len(extended)))
    pack_into('<II',metadata,header,META_SIZE,len(extended))
    metadata.extend(extended)
    extent = align(len(metadata),512)
    pack_into('<8s6I2HI',prefix,SECTION_TABLE_SLOT,b'.sntext\0',len(metadata),NEW_RVA,extent,SIZE,0,0,0,0,0x40000040)
    pack_into('<H',prefix,PE_SECTION_COUNT,5)
    initialized, = unpack_from('<I',stock,PE_INITIALIZED)
    pack_into('<I',prefix,PE_INITIALIZED,initialized+extent)
    pack_into('<I',prefix,PE_IMAGE_SIZE,NEW_RVA+align(len(metadata),8192))
    pack_into('<II',prefix,CLI_POINTERS,NEW_RVA,len(metadata))
    return bytes(prefix)+metadata+bytes(extent-len(metadata))


def inspect(raw, table):
    pin = STOCK_SHA256
    if len(raw) == SIZE:
        require(sha256(raw).hexdigest() == pin,'Wrong WEE1 installed unsigned assembly')
        return raw,extract(raw,table),table
    require(SIZE + META_SIZE < len(raw) <= MAX_NATIVE,'WEE1 modified assembly exceeds its bounded extent')
    stock = bytearray(raw[:SIZE])
    stock[SECTION_TABLE_SLOT:SECTION_TABLE_SLOT+40] = bytes(40)
    pack_into('<H',stock,PE_SECTION_COUNT,4)
    initialized, = unpack_from('<I',raw,PE_INITIALIZED)
    extra = len(raw)-SIZE
    require(initialized>=extra,'Invalid WEE1 section initializer')
    pack_into('<I',stock,PE_INITIALIZED,initialized-extra)
    pack_into('<I',stock,PE_IMAGE_SIZE,NEW_RVA)
    pack_into('<II',stock,CLI_POINTERS,META_RVA,META_SIZE)
    for token,positions in table.items():
        for at in positions:
            pack_into('<I',stock,at,token)
    stock = bytes(stock)
    require(sha256(stock).hexdigest() == pin,'WEE1 bytes outside the known display edits differ')
    values = extract(stock,table)
    rva,extent = unpack_from('<II',raw,CLI_POINTERS)
    require(rva==NEW_RVA and META_SIZE < extent <= extra,'Wrong WEE1 appended metadata extent')
    _,heap = string_stream(raw[SIZE:SIZE+extent])
    for token,positions in table.items():
        got = {unpack_from('<I',raw,at)[0] for at in positions}
        require(len(got)==1,'WEE1 repeated native display return aliases disagree')
        revised, = got
        if revised != token:
            require(revised>>24 == 0x70,'WEE1 edit is not a user-string reference')
            values[key(token)] = user_text(heap,revised&0xffffff)
    require(emit(stock,values,table) == raw,'WEE1 assembly differs outside the qualified name return scope')
    return stock,values,table


def validate(config):
    require(isinstance(config,Mapping) and dict(config)==CONFIG,'Select the exact WEE1 HD name route')


def payload(values):
    return json.dumps(values,ensure_ascii=False,separators=(',',':')).encode('utf8')


def document_fields(raw):
    require(type(raw) is bytes and len(raw) <= MAX_JSON,'WEE1 display document is outside its byte bound')
    values = json.loads(raw)
    require(type(values) is dict and any(values.keys()=={key(token) for token in table} for table in RETURN_OPERANDS.values())
            and all(type(value) is str for value in values.values()),'Unexpected WEE1 display document keys')
    return values


class BacklogFormat:
    api_version, version, format_id = 1,'1.0.0',FORMAT
    validate_config = staticmethod(validate)

    def parse(self, raw, config):
        try:
            validate(config)
            values = document_fields(raw)
            return Document(FORMAT,raw,tuple(Unit(identity,value) for identity,value in values.items()),None)
        except (GameAssetError,ValueError) as error:
            raise FormatError('wee_backlog',str(error)) from error

    def render(self, document, translations, config):
        values = {unit.key:unit.source for unit in self.parse(document.raw,config).units}
        try:
            require(isinstance(translations,Mapping) and translations.keys() <= values.keys(),
                    'WEE1 display edits contain unrecognized keys')
            for identity,value in translations.items():
                if value != values[identity]:
                    new_string(value)
                    values[identity] = value
            return payload(values)
        except GameAssetError as error:
            raise FormatError('wee_backlog',str(error)) from error


class BacklogPackage:
    api_version, version, can_write, codec_id = 2,'1.0.0',True,PACKAGE
    validate_config = staticmethod(validate)

    def validate_context(self, config, *, context):
        validate(config)
        require(type(context) is NativePackageContext and context.source_locale in SOURCE_BRANCH,
                'Unsupported WEE1 backlog source language')

    def snapshot(self, sources, config, context):
        self.validate_context(config,context=context)
        require(set(sources)=={CARRIER},'Expected exactly one qualified WEE1 assembly')
        source = sources[CARRIER]
        source.seek(0)
        raw = source.read(MAX_NATIVE+1)
        table = RETURN_OPERANDS[SOURCE_BRANCH[context.source_locale]]
        stock,values,_ = inspect(raw,table)
        rendered = payload(values)
        fingerprint = (sha256(raw).digest(),context.source_locale,context.target_locale)
        index = ArchiveIndex(PACKAGE,(ArchiveMember('names',MEMBER,len(rendered)),),fingerprint)
        return raw,stock,table,rendered,index

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources,config,context)[-1]

    def read_member(self, sources, index, member_key, output, config, *, context):
        _,_,_,rendered,current = self.snapshot(sources,config,context)
        require(not _aliases(sources[CARRIER],output) and index==current and index.state==current.state and member_key=='names','WEE1 read snapshot changed')
        _write(output,rendered)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        raw,stock,table,_,current = self.snapshot(sources,config,context)
        require(set(outputs)=={CARRIER},'Missing WEE1 assembly output')
        source,output = sources[CARRIER],outputs[CARRIER]
        require(not _aliases(source,output) and _size(output)==0 and index==current and index.state==current.state
                and isinstance(replacements,Mapping) and set(replacements)<={'names'},'WEE1 rebuild snapshot changed')
        if not replacements:
            _write(output,raw)
            return
        stream = replacements['names']
        require(not _aliases(stream,source) and not _aliases(stream,output),'WEE1 replacement aliases an archive stream')
        stream.seek(0)
        rendered = stream.read(MAX_JSON+1)
        try:
            result = emit(stock,document_fields(rendered),table)
        except ValueError as error:
            raise GameAssetError('wee_backlog','Invalid WEE1 display JSON') from error
        require(self.snapshot(sources,config,context)[0]==raw,'WEE1 source changed during display rebuild')
        _write(output,result)
