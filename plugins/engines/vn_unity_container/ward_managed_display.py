# SPDX-License-Identifier: GPL-3.0-only
"""Exact Ward managed display projections and joint Placebo mask transport."""

from collections.abc import Mapping
from hashlib import sha256
import json
from struct import pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .ward_placebo_dots import FILE_SIZE, SLICES, WIDTH, binary_layout, native_mask


ARCHIVE = 'vn_unity_container:ward-managed-display-and-masks'
FORMAT = 'vn_unity_container:ward-managed-display-fields'
VARIANT = 'ward-5.6.4p4-unsigned-exact-managed-display-v1'
CONFIG = {'variant':VARIANT}
MEMBER = 'display-labels.ward-json'
SECTION = 536
TABLE = 1040
OLD_META = 1_802_268
OLD_META_RVA = 1_809_436
META_SIZE = 1_263_328
US_HEADER = 64
OLD_US = 2_645_528
ACTIVE_US = 375_149
NEW_RVA = 3_104_768
INITIALIZED = 6656
MAX_FILE = FILE_SIZE + 2*1024**2
MAX_JSON = 64*1024

# Each tuple is the original #US index and the exact display-only ldstr
# operand offsets. Other references to the same original index are retained.
ROUTES = {
    'chapter-00': (141720,(370435,1736089)), 'chapter-01': (141830,(370563,1736095)),
    'chapter-02': (141972,(370683,1736101)), 'chapter-03': (142108,(370803,1736107)),
    'chapter-04': (142226,(370920,1736113)), 'chapter-05': (142336,(371034,1736119)),
    'chapter-06': (142454,(371186,1736125)), 'chapter-07': (142552,(371299,1736131)),
    'chapter-10': (142636,(371417,1736137)), 'chapter-11': (142778,(371538,1736143)),
    'chapter-12': (142906,(371659,1736149)), 'chapter-13': (143024,(371777,1736155)),
    'chapter-14': (143144,(371926,1736161)), 'chapter-20': (143236,(372044,1736167)),
    'chapter-21': (143342,(372168,1736173)), 'chapter-22': (143440,(372289,1736179)),
    'chapter-23': (143556,(372410,1736185)), 'chapter-24': (143662,(372528,1736191)),
    'chapter-25': (143752,(372643,1736197)), 'chapter-26': (143838,(372795,1736203)),
    'chatpoint-suffix': (368356,(1635479,)), 'chatpoint-caption': (291176,(1194551,1256415)),
}


def require(value, message):
    if not value:
        raise GameAssetError('ward_managed_display',message)


def align(value, alignment):
    return (value + alignment - 1)//alignment*alignment


def valid_config(config):
    require(configuration(config) == CONFIG, 'Select the exact unsigned Ward managed display edition')


def decode_text(raw, heap, index, limit):
    start = heap+index
    require(0 < index < limit and start < len(raw),'Ward managed display token is outside its string heap')
    first = raw[start]
    if first < 0x80:
        length,header = first,1
    else:
        require(first < 0xc0 and start+1 < len(raw),'Ward managed text length is invalid')
        length,header = ((first&0x3f)<<8)|raw[start+1],2
    start += header
    end = start+length
    require(3 <= length <= 1025 and length%2 == 1 and end <= min(heap+limit,len(raw)),
            'Ward managed text length exceeds the qualified heap')
    try:
        return raw[start:end-1].decode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('ward_managed_display','Ward managed text encoding is invalid') from exc


def user_string(text):
    if type(text) is not str or not 1 <= len(text) <= 512 or any(ord(c)<32 and c not in '\n\t' for c in text):
        raise GameAssetError('ward_managed_display','Use 1 to 512 UTF-16 units without control characters')
    try:
        raw = text.encode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('ward_managed_display','Ward labels must use valid Unicode') from exc
    length = len(raw)+1
    require(length <= 1025,'Ward label exceeds 512 UTF-16 units')
    flags = frozenset(range(1,9)) | frozenset(range(14,32)) | {39,45,127}
    prefix = bytes((length,)) if length < 128 else bytes((0x80|(length>>8),length&255))
    special = any(high or low in flags for low,high in zip(raw[::2],raw[1::2],strict=True))
    return prefix+raw+bytes((special,))


def stock_labels(raw):
    return {key:decode_text(raw,OLD_US,token,ACTIVE_US) for key,(token,_) in ROUTES.items()}


def original_headers(stock):
    stock[SECTION:SECTION+40] = bytes(40)
    pack_into('<H',stock,134,4)
    pack_into('<I',stock,160,INITIALIZED)
    pack_into('<I',stock,208,NEW_RVA)
    pack_into('<II',stock,TABLE,OLD_META_RVA,META_SIZE)
    for token,positions in ROUTES.values():
        for at in positions:
            pack_into('<I',stock,at,0x70000000|token)


def emit(stock, values):
    binary_layout(stock)
    previous = stock_labels(stock)
    require(set(values) == set(ROUTES),'Expected the complete Ward display field set')
    changed = {key:values[key] for key in ROUTES if values[key] != previous[key]}
    if not changed:
        return stock
    heap = bytearray(stock[OLD_US:OLD_US+ACTIVE_US])
    rebuilt = bytearray(stock)
    for key,text in changed.items():
        token = 0x70000000|len(heap)
        heap.extend(user_string(text))
        for at in ROUTES[key][1]:
            pack_into('<I',rebuilt,at,token)
    heap.extend(bytes(align(len(heap),4)-len(heap)))
    metadata = bytearray(stock[OLD_META:OLD_META+META_SIZE])
    pack_into('<II',metadata,US_HEADER,META_SIZE,len(heap))
    metadata.extend(heap)
    extent = align(len(metadata),512)
    pack_into('<8s6I2HI',rebuilt,SECTION,b'.sntext\0',len(metadata),NEW_RVA,extent,FILE_SIZE,0,0,0,0,0x40000040)
    pack_into('<H',rebuilt,134,5)
    pack_into('<I',rebuilt,160,INITIALIZED+extent)
    pack_into('<I',rebuilt,208,NEW_RVA+align(len(metadata),8192))
    pack_into('<II',rebuilt,TABLE,NEW_RVA,len(metadata))
    return bytes(rebuilt)+metadata+bytes(extent-len(metadata))


def inspect(raw):
    if len(raw) == FILE_SIZE:
        binary_layout(raw)
        return raw,stock_labels(raw)
    require(FILE_SIZE+META_SIZE+ACTIVE_US < len(raw) <= MAX_FILE,'Ward managed attachment is outside the qualified size')
    stock = bytearray(raw[:FILE_SIZE])
    original_headers(stock)
    stock = bytes(stock)
    binary_layout(stock)
    previous = stock_labels(stock)
    _,extent = unpack_from('<II',raw,TABLE)
    relative,heap_size = unpack_from('<II',raw,FILE_SIZE+US_HEADER)
    require(relative == META_SIZE and ACTIVE_US < heap_size <= ACTIVE_US+len(ROUTES)*1028+4
            and extent == META_SIZE+heap_size and FILE_SIZE+extent <= len(raw),'Ward appended string heap geometry changed')
    heap = FILE_SIZE+relative
    values = {}
    for key,(stock_token,positions) in ROUTES.items():
        tokens = {unpack_from('<I',raw,at)[0] for at in positions}
        require(len(tokens) == 1,'Ward repeated display aliases disagree')
        token, = tokens
        if token == 0x70000000|stock_token:
            values[key] = previous[key]
        else:
            require(token>>24 == 0x70 and token&0xffffff >= ACTIVE_US,'Ward managed display token is outside owned captions')
            values[key] = decode_text(raw,heap,token&0xffffff,heap_size)
    require(emit(stock,values) == raw,'Ward file differs outside the qualified string or mask data')
    return stock,values


def payload(values):
    return json.dumps(values,ensure_ascii=False,separators=(',',':')).encode('utf8')


def parse_payload(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_JSON,'Ward display document is too large')
    try:
        values = json.loads(raw.decode('utf8'))
    except (UnicodeError,ValueError,RecursionError) as exc:
        raise GameAssetError('ward_managed_display','Ward display document is invalid') from exc
    require(type(values) is dict and set(values) == set(ROUTES) and all(type(text) is str for text in values.values()),
            'Ward display document keys do not match the original fields')
    require(payload(values) == raw,'Ward display document is not the exact canonical structure')
    return values


class WardManagedDisplayFormat:
    api_version, version, format_id = 1,'1.0.0',FORMAT
    validate_config = staticmethod(valid_config)

    def parse(self, raw, config):
        try:
            self.validate_config(config)
            values = parse_payload(raw)
            return Document(FORMAT,raw,tuple(Unit(key,values[key]) for key in ROUTES),None)
        except GameAssetError as exc:
            raise FormatError('ward_managed_display',str(exc)) from exc

    def render(self, document, translations, config):
        try:
            require(type(document) is Document and document == self.parse(document.raw,config)
                    and isinstance(translations,Mapping) and set(translations) <= set(ROUTES),
                    'Ward display fields do not match the source snapshot')
            values = {unit.key:unit.source for unit in document.units}
            for key,value in translations.items():
                if value != values[key]:
                    user_string(value)
                    values[key] = value
            return payload(values)
        except GameAssetError as exc:
            raise FormatError('ward_managed_display',str(exc)) from exc


class WardManagedDisplayArchive:
    api_version, version, can_write, codec_id = 1,'1.0.0',True,ARCHIVE
    validate_config = staticmethod(valid_config)

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def snapshot(self, source, config):
        self.validate_config(config)
        if self.cancellation is not None:
            self.cancellation.check()
        source.seek(0)
        raw = source.read(MAX_FILE+1)
        stock,values = inspect(raw)
        document = payload(values)
        members = tuple(ArchiveMember(key,key+'.ward-dots',WIDTH*height*4) for key,(_,height) in SLICES.items())
        index = ArchiveIndex(ARCHIVE,members+(ArchiveMember('labels',MEMBER,len(document)),),sha256(raw).digest())
        return raw,stock,values,document,index

    def inspect(self, source, config):
        return self.snapshot(source,config)[-1]

    def read_member(self, source, index, member_key, output, config):
        _,stock,_,document,current = self.snapshot(source,config)
        require(not _aliases(source,output) and index == current,'Ward managed source snapshot changed')
        member = current.member(member_key)
        if member.key == 'labels':
            data = document
        else:
            offset,_ = SLICES[member.key]
            data = stock[offset:offset+member.size]
        _write(output,data)

    def rebuild(self, source, index, replacements, output, config):
        raw,stock,values,_,current = self.snapshot(source,config)
        require(not _aliases(source,output) and _size(output) == 0 and index == current,'Ward managed rebuild snapshot changed')
        revised = bytearray(stock)
        for key,stream in mapping(replacements,len(current.members)).items():
            require(not _aliases(stream,source) and not _aliases(stream,output),'Ward managed replacement stream aliases its carrier')
            member = current.member(key)
            stream.seek(0)
            if member.key == 'labels':
                values = parse_payload(stream.read(MAX_JSON+1))
            else:
                offset,height = SLICES[key]
                bitmap = stream.read(member.size+1)
                native_mask(bitmap,height)
                revised[offset:offset+member.size] = bitmap
        target = emit(bytes(revised),values)
        require(self.snapshot(source,config)[0] == raw,'Ward managed source changed during rebuild')
        _write(output,target)
