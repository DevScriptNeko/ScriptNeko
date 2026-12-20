# SPDX-License-Identifier: GPL-3.0-only
"""Pure native replay for the exact non-stackable two-row LMRR English recipe."""
from base64 import b64decode, b64encode
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
from struct import pack, pack_into, unpack_from
from unicodedata import category
from zlib import crc32

from scriptneko.game_patches.errors import PatchError

from .lmrr_csv_hash import append_hash, fingerprint
from .lmrr_csv_lz4 import _decode_python, literals


PREFIX = "Love, Money, Rock'n'Roll_Data/StreamingAssets/aa/"
OLD_BUNDLE = PREFIX + 'StandaloneWindows64/46461dd536697acd3c4520cbd92c692e.bundle'
SCENARIO = PREFIX + 'StandaloneWindows64/1b413943a8ee1bb2c2165c3a3e9d3cfa.bundle'
CATALOG, SIDECAR, SETTINGS = (PREFIX + name for name in ('catalog.json', 'catalog.hash', 'settings.json'))
STOCK = {
    OLD_BUNDLE: (4838526, '7fa4f474b83087a67c4c37877ed4329529a903d8ca86a3489b7fe9ec1f6e5114'),
    SCENARIO: (1957872, 'ad035f130e6d26cb33fb8bf204357b3f86d24304d188d772a5a5161c3c0d33d9'),
    CATALOG: (4549394, '69f05bf0e9a7ad7fe35a001200ddea6dba6b61eb9269a845d2a4e4bfeb4aaa4c'),
    SIDECAR: (32, '2eef89df6cc1d8c984013daf6f4fa13c9c0b30b978d5e0877fe948338aee8231'),
    SETTINGS: (4335, 'a609cb9b06f61f8810cd8ea1cbb6e726af88bc47a5c606d2a013f8540d9ec7b3'),
}
OLD_CAB = (10696220, '647e9ddbcb416272a9a4ef5daa740502a108757c03d3f0a2fc1689c3a2ffd6d8')
CAB_DATA = 8144
METADATA_ROW = 521
METADATA_OPTIONS = (438321,438474,438478,688)
PHYSICAL_START = 480
VIRTUAL_BLOCK_CAP = 4*1024**2
BUNDLE_LIMIT = 17*1024**2
CATALOG_LIMIT = 5*1024**2
TEXT_LIMIT = 65536
EDIT_SIZE_LIMIT = 8*TEXT_LIMIT+1024
CONTROL = re.compile(r'[\\<>{}\[\]]')
OPTIONS_CRC = 3890000769


@dataclass(frozen=True)
class Field:
    layout_slot: int
    data_offset: int
    size: int
    csv: str
    native: str
    anchor: re.Pattern
    old_source_digest: str


FIELDS = {
    'text17380': Field(2988,1002496,39084,'el/day17.csv','day17',
        re.compile(r'(?m)^"text17380\r\n";([^\r\n]*)(?=\r?$)'),
        '77226e21cb2874538d38a613610aff0b0020159b2b15ce92ff6de8d9f6bbb239'),
    'text23322': Field(7788,10077024,109508,'el/day28.csv','day28',
        re.compile(r'(?m)^text23322;()(?=\r?$)'),
        '5811bfd60637deec9cc95acae13e0d5965b157196911f631f7a6c7255dda5979'),
}


def require(condition, code='invalid_package'):
    if not condition:
        raise PatchError(code)


def identity(raw):
    return {'size':len(raw),'sha256':sha256(raw).hexdigest()}


def stock_identity(path):
    size,stamp = STOCK[path]
    return {'size':size,'sha256':stamp}


def checkpoint_or_noop(checkpoint):
    return checkpoint if checkpoint is not None else lambda: None


def validate_values(values):
    require(type(values) is dict and 1 <= len(values) <= len(FIELDS) and set(values) <= FIELDS.keys())
    for key,value in values.items():
        require(type(value) is str and 0 < len(value) <= TEXT_LIMIT and bool(value.strip())
                and not (CONTROL.search(value) or '"' in value)
                and all(category(char) not in {'Cc','Cs'} for char in value),'invalid_payload')
        require(sha256(value.encode('utf-8')).hexdigest()!=FIELDS[key].old_source_digest,'invalid_payload')
    return values


def chunked(raw,size):
    return (raw[i:i+size] for i in range(0,len(raw),size))


def basename(version):
    require(type(version) is str and re.fullmatch('[a-f0-9]{32}',version) is not None)
    return version+'.bundle'


def target_path(version):
    return str(PurePosixPath(OLD_BUNDLE).with_name(basename(version)))


def unpack_stock(raw, checkpoint):
    require(identity(raw)==stock_identity(OLD_BUNDLE),'source_changed')
    require(raw[:24]==b'UnityFS\0\x00\x00\x00\x085.x.x\0' + b'0.0.0\0','source_changed')
    size,stored,expanded,flags = unpack_from('>QIII',raw,24)
    require((size,stored,expanded,flags)==(len(raw),430,901,0x243) and raw[44:48]==bytes(4),'source_changed')
    require(raw[48+stored:PHYSICAL_START]==bytes(2),'source_changed')
    meta = _decode_python(raw[48:48+stored],expanded,901,checkpoint)
    require(meta[:16] == bytes(16) and unpack_from('>i',meta,16)==(82,),'source_changed')
    table_end = 20+82*10
    parts, physical = [],PHYSICAL_START
    for offset in range(20,table_end,10):
        plain,length,method = unpack_from('>IIH',meta,offset)
        require(method==3 and 0 < plain <=131072 and 0<length<=len(raw)-physical,'source_changed')
        parts.append(_decode_python(raw[physical:physical+length],plain,131072,checkpoint))
        physical+=length
    require(physical==len(raw),'source_changed')
    count,offset,length,flags = unpack_from('>iqqI',meta,table_end)
    require((count,offset,length,flags)==(1,0,OLD_CAB[0],4),'source_changed')
    node = meta[table_end+24:]
    require(re.fullmatch(rb'CAB-[0-9a-f]{32}\0',node) is not None,'source_changed')
    expanded = b''.join(parts)
    require((len(expanded),sha256(expanded).hexdigest())==OLD_CAB,'source_changed')
    return expanded, meta[20:table_end], node


def rewrite_value(data, key, field, value):
    prefix = pack('<i',5)+field.native.encode('ascii')+bytes(3)
    length, = unpack_from('<i',data,12)
    start,end=16,16+length
    require(data[:12] == prefix and data[start:start+3]==b'\xef\xbb\xbf'
            and len(data)==end+(-end)%4 and not any(data[end:]),'source_changed')
    text = data[start+3:end].decode('utf-8')
    match = tuple(field.anchor.finditer(text))
    require(len(match)==1,'source_changed')
    first,last = match[0].span(1)
    left = text[:first]
    if key=='text17380':
        require(left.endswith('"text17380\r\n";') and match[0].start()==0,'source_changed')
        left = '"text17380";'
    encoded = b'\xef\xbb\xbf'+(left+'"""'+value+'"""'+text[last:]).encode('utf-8')
    result = prefix+pack('<i',len(encoded))+encoded
    return result+bytes((-len(result))%4)


def render_bundle(raw, values, checkpoint):
    stock, old_table, node_name = unpack_stock(raw,checkpoint)
    require(unpack_from('>Q',stock,24)==(len(stock),),'source_changed')
    prefix, data, tail = bytearray(stock[:CAB_DATA]), stock[CAB_DATA:], bytearray()
    for key,field in FIELDS.items():
        if key not in values:
            continue
        checkpoint()
        require(unpack_from('<QI',prefix,field.layout_slot)==(field.data_offset,field.size),'source_changed')
        native = data[field.data_offset:field.data_offset+field.size]
        require(len(native)==field.size,'source_changed')
        new_record=rewrite_value(native,key,field,values[key])
        tail+=bytes((-(len(data)+len(tail)))%8)
        pack_into('<QI',prefix,field.layout_slot,len(data)+len(tail),len(new_record))
        tail+=new_record
    packed_size = len(prefix)+len(data)+len(tail)
    pack_into('>Q',prefix,24,packed_size)
    authored = bytes(prefix)+data+tail
    count, table = 82, bytearray(old_table)
    for offset in range(0,len(authored),VIRTUAL_BLOCK_CAP):
        size = min(len(authored)-offset,VIRTUAL_BLOCK_CAP)
        table+=pack('>IIH',size,size,0)
        count+=1
    raw_metadata = bytes(16)+pack('>i',count)+table+pack('>iqqI',1,len(stock),len(authored),4)+node_name
    meta=literals(raw_metadata)
    header = bytearray(raw[:48])
    padding = bytes((-(48+len(meta)))%16)
    total = 48+len(meta)+len(padding)+len(raw)-PHYSICAL_START+len(authored)
    require(total<=BUNDLE_LIMIT,'invalid_payload')
    pack_into('>QIII',header,24,total,len(meta),len(raw_metadata),0x243)
    content_hash = append_hash(chunked(authored[CAB_DATA:],4096),checkpoint)
    version = append_hash(chunked(append_hash((content_hash,),checkpoint),4),checkpoint).hex()
    checksum = crc32(authored, crc32(stock))
    require(version!=PurePosixPath(OLD_BUNDLE).stem and checksum!=0,'invalid_payload')
    return bytes(header)+meta+padding+raw[PHYSICAL_START:]+authored, version, checksum


def token_replace(raw, pattern, replacement):
    match = tuple(pattern.finditer(raw))
    require(len(match)==1,'source_changed')
    first,last = match[0].span(1)
    return raw[:first]+replacement+raw[last:]


def metadata_token(key):
    return re.compile(rb'"'+key+rb'"\s*:\s*"([A-Za-z0-9+/=]*)"')


def numeric_token(key):
    return re.compile(rb'"'+key+rb'"\s*:\s*(0|[1-9][0-9]*)(?=\s*[,}])')


def render_catalogue(stock, version, checksum, size):
    require(identity(stock)==stock_identity(CATALOG),'source_changed')
    data=json.loads(stock)
    entries=bytearray(b64decode(data['m_EntryDataString'],validate=True))
    extra=b64decode(data['m_ExtraDataString'],validate=True)
    require(len(entries)==4+10592*28 and len(extra)==1546330,'source_changed')
    pos=4+METADATA_ROW*28
    data_offset,length_at,json_at,count=METADATA_OPTIONS
    require(unpack_from('<i',entries,pos)==(METADATA_ROW,) and
            unpack_from('<i',entries,pos+16)==(data_offset,) and unpack_from('<i',extra,length_at)==(count,),
            'source_changed')
    original=extra[json_at:json_at+count].decode('utf-16le').encode()
    options = json.loads(original)
    old=PurePosixPath(OLD_BUNDLE)
    require(options['m_Crc']==OPTIONS_CRC and options['m_BundleSize']==STOCK[OLD_BUNDLE][0]
            and options['m_Hash']==old.stem and options['m_UseCrcForCachedBundles'] is True
            and options['m_UseUWRForLocalBundles'] is False,'source_changed')
    replaced = token_replace(original,numeric_token(b'm_Crc'),str(checksum).encode())
    replaced = token_replace(replaced,numeric_token(b'm_BundleSize'),str(size).encode())
    old_token=old.stem.encode()
    require(replaced.count(old_token)==1,'source_changed')
    replaced=replaced.replace(old_token,version.encode()).decode().encode('utf-16le')
    following = extra + extra[data_offset:length_at] + pack('<i',len(replaced)) + replaced
    pack_into('<i',entries,pos+16,len(extra))
    changed=token_replace(stock,metadata_token(b'm_EntryDataString'),b64encode(entries))
    changed=token_replace(changed,metadata_token(b'm_ExtraDataString'),b64encode(following))
    identity_path = data['m_InternalIds'][METADATA_ROW]
    require(identity_path.endswith(old.name),'source_changed')
    new_id=identity_path.removesuffix(old.name)+basename(version)
    existing=json.dumps(identity_path).encode()
    require(new_id not in data['m_InternalIds'] and changed.count(existing)==1,'source_changed')
    changed=changed.replace(existing,json.dumps(new_id).encode())
    require(len(changed)<=CATALOG_LIMIT,'invalid_payload')
    return changed


def render(bundle, stock_catalogue, stock_sidecar, values, checkpoint=None):
    """Derive all installed files from exact local originals and approved text only."""
    validate_values(values)
    check=checkpoint_or_noop(checkpoint)
    require(identity(stock_sidecar)==stock_identity(SIDECAR),'source_changed')
    require(fingerprint(stock_catalogue,check)==stock_sidecar,'source_changed')
    native, version, checksum=render_bundle(bundle,values,check)
    catalogue=render_catalogue(stock_catalogue,version,checksum,len(native))
    return target_path(version), native, catalogue, fingerprint(catalogue,check), checksum
