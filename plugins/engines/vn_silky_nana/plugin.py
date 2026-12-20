# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Silky ARC streams, AKB inner rectangles and fixed-position English literals."""
import hashlib
import re
import struct
from collections.abc import Mapping
from functools import lru_cache
from scriptneko.sdk import (ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError,
                            ImageDocument, ImageFrame, Unit, decode_png_rgba, encode_rgba_png)

ARC = {"variant": "silky-directory-scenarios-v1"}
ART = {"variant": "silky-directory-layer-v1"}
AKB = {"variant": "akb-rectangles-v1"}
MES = {"variant": "mes-indexed-english-fixed-v1"}
PREFIX = "vn_silky_nana:"
LIMIT = 16 * 1024**2


def require(test):
    if not test:
        raise GameAssetError("format", "Unsupported or inconsistent Silky native data")


def _inflate(source, history):
    pos = 0
    dst = 4096
    while pos < len(source):
        flags = source[pos]
        pos += 1
        for bit in range(8):
            if pos == len(source):
                break
            if (flags >> bit) & 1:
                if dst >= len(history):
                    raise ValueError("Literal overflow")
                history[dst] = source[pos]
                dst += 1
                pos += 1
            else:
                if pos + 2 > len(source):
                    raise ValueError("Truncated copy pair")
                low = source[pos]
                high = source[pos + 1]
                pos += 2
                n = (high & 15) + 3
                if dst + n > len(history):
                    raise ValueError("Copy overflow")
                slot = low + ((high & 240) << 4)
                distance = (dst - 19 - slot) % 4096 + 1
                for _ in range(n):
                    history[dst] = history[dst - distance]
                    dst += 1
    if dst != len(history):
        raise ValueError("Short decompressed data")
    return history[4096:]


def inflate(source, n):
    return _inflate(source, bytearray(n+4096))


@lru_cache(maxsize=1)
def decoder():
    try:
        import numpy as np
        from numba import njit
        fast = njit(nogil=True)(_inflate)
        if bytes(fast(np.array([1, 21], dtype=np.uint8), np.zeros(4097,dtype=np.uint8))) == b'\x15':
            return lambda raw, n: fast(np.frombuffer(raw, dtype=np.uint8), np.zeros(n+4096,dtype=np.uint8))
    except Exception:
        pass
    return inflate


def unpack(raw, n):
    require(1 <= n <= LIMIT and 1 <= len(raw) <= LIMIT)
    try:
        return bytes(decoder()(raw, n))
    except (ValueError, IndexError) as exc:
        raise GameAssetError("format", "Invalid Silky compressed stream") from exc


def pack(raw):
    # The native format permits a literal-only stream. No back-reference search.
    size = len(raw)
    total = size + (size + 7) // 8
    encoded = bytearray(total)
    encoded[0::9] = b'\xff' * ((size + 7) // 8)
    for i in range(8):
        encoded[1+i::9] = raw[i::8]
    if size % 8:
        encoded[total-1-size%8] = (1 << (size%8)) - 1
    return bytes(encoded)


def geometry(raw):
    require(type(raw) is bytes and 32 < len(raw) <= LIMIT)
    signature,w,h,flags,background,x,y,right,bottom = struct.unpack_from('<4sHHIIiiii',raw)
    require(signature == b'AKB ' and flags in (0x400000ff, 0x80000000, 0xc00000ff))
    require(0 <= x < right <= w <= 8192 and 0 <= y < bottom <= h <= 8192)
    channels = 3 if flags & 0x40000000 else 4
    require((right-x)*(bottom-y)*channels <= 12*1024**2)
    return right-x,bottom-y,channels


def pixels(raw):
    import numpy as np
    w,h,c = geometry(raw)
    planes = np.frombuffer(unpack(raw[32:],w*h*c),dtype=np.uint8).reshape(h,w,c)[::-1].copy()
    np.cumsum(planes[0], axis=0, dtype=np.uint8, out=planes[0])
    np.cumsum(planes, axis=0, dtype=np.uint8, out=planes)
    output = np.full((h,w,4),255,dtype=np.uint8)
    output[:,:,:3] = planes[:,:,2::-1]
    if c == 4:
        output[:,:,3] = planes[:,:,3]
    return output.tobytes()


class Image:
    api_version = 1
    codec_id = PREFIX + "akb"
    version = "1.0.0"
    can_write = True

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) == AKB)

    def decode(self, raw, config):
        self.validate_config(config)
        w,h,c = geometry(raw)
        png = encode_rgba_png(w,h,pixels(raw))
        return ImageDocument(self.codec_id, raw, (ImageFrame('rect',png,w,h),))

    def encode(self, document, replacements, config):
        import numpy as np
        self.validate_config(config)
        require(type(document) is ImageDocument and self.decode(document.raw,config) == document)
        require(isinstance(replacements, Mapping) and set(replacements) <= {'rect'})
        if not replacements:
            return document.raw
        w,h,c = geometry(document.raw)
        width,height,rgba = decode_png_rgba(replacements['rect'])
        require((w,h) == (width,height))
        if rgba == pixels(document.raw):
            return document.raw
        arr = np.frombuffer(rgba,dtype=np.uint8).reshape(h,w,4)
        if c == 3:
            require(bool((arr[:,:,3] == 255).all()))
        bgr = arr[:,:,[2,1,0,3]][:,:,:c]
        delta = bgr.copy()
        delta[0,1:] -= bgr[0,:-1]
        delta[1:] -= bgr[:-1]
        output = document.raw[:32] + pack(delta[::-1].tobytes())
        require(pixels(output) == rgba)
        return output


def extent(stream):
    stream.seek(0, 2)
    return stream.tell()


def read(stream, pos, amount):
    stream.seek(pos)
    data = bytearray()
    while len(data) < amount:
        part = stream.read(min(amount-len(data),65536))
        require(type(part) is bytes and 0 < len(part) <= min(amount-len(data),65536))
        data.extend(part)
    return bytes(data)


def emit(output, data):
    for start in range(0,len(data),65536):
        piece = data[start:start+65536]
        require(output.write(piece) == len(piece))


def header(source):
    total = extent(source)
    require(4 <= total < 2**31)
    length = int.from_bytes(read(source,0,4),'little')
    require(14 <= length <= 262144)
    return total, read(source,4,length)


class Archive:
    api_version = 1
    codec_id = PREFIX + "arc"
    version = "1.0.0"
    can_write = True

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) in (ARC, ART))

    def inspect(self, source, config):
        self.validate_config(config)
        art = dict(config) == ART
        total, index = header(source)
        base = len(index)+4
        cursor = 0
        names = set()
        members = []
        ledger = {}
        while cursor < len(index):
            n = index[cursor]
            entry = cursor + 1 + n
            require(0 < n <= 127 and entry+12 <= len(index) and len(members)<8192)
            tag = index[cursor+1:entry]
            require(tag not in names)
            names.add(tag)
            size,native,pos = struct.unpack_from('>III',index,entry)
            require(pos == base and 1 <= size <= LIMIT and 1 <= native <= LIMIT and pos+size<=total)
            if art:
                require(size==native and read(source,pos,4)==b'AKB ')
            key = f"entry-{len(members):04d}"
            members.append(ArchiveMember(key, key+('.akb' if art else '.mes'), native))
            ledger[key] = (entry,pos,size,native,hashlib.sha256(read(source,pos,size)).digest())
            base += size
            cursor = entry+12
        require(base==total and cursor==len(index))
        return ArchiveIndex(self.codec_id,tuple(members),(total,index,art,ledger))

    def read_member(self, source, index, key, output, config):
        self.validate_config(config)
        require(type(index) is ArchiveIndex and index.codec_id==self.codec_id)
        total,metadata,art,ledger = index.state
        require(header(source)==(total,metadata) and art==(dict(config)==ART))
        require(type(key) is str and key in ledger and output is not source and extent(output)==0)
        entry,pos,size,native,digest = ledger[key]
        require(0<=entry<=len(metadata)-12 and 1<=size<=LIMIT and 1<=native<=LIMIT)
        require((size,native,pos)==struct.unpack_from('>III',metadata,entry))
        raw = read(source,pos,size)
        require(hashlib.sha256(raw).digest()==digest)
        emit(output,raw if size==native else unpack(raw,native))

    def prepare(self, art, old, new):
        if art:
            require(old[:32] == new[:32])
            pixels(new)
            return new
        require(len(new) == len(old))
        verify_change(old, new)
        packed = pack(new)
        require(len(packed) <= LIMIT and unpack(packed, len(new)) == new)
        return packed

    def rebuild(self, source, index, replacements, output, config):
        require(type(index) is ArchiveIndex and isinstance(replacements,Mapping) and output is not source and extent(output)==0)
        current=self.inspect(source,config)
        require(current==index and current.state==index.state)
        total,metadata,art,ledger=current.state
        require(set(replacements)<=set(ledger))
        prepared={}
        sizes={}
        budget=0
        for key,stream in replacements.items():
            require(stream is not source and stream is not output)
            amount=extent(stream)
            budget+=amount
            require(1<=amount<=LIMIT and budget<=256*1024**2)
            changed=read(stream,0,amount)
            entry,pos,size,native,digest=ledger[key]
            old=read(source,pos,size)
            require(hashlib.sha256(old).digest()==digest)
            original=old if size==native else unpack(old,native)
            if original==changed:
                continue
            prepared[key]=self.prepare(art,original,changed)
            sizes[key]=amount
        pointer=len(metadata)+4
        directory=bytearray(metadata)
        for key,(entry,pos,size,native,digest) in ledger.items():
            amount=len(prepared[key]) if key in prepared else size
            struct.pack_into('>III',directory,entry,amount,sizes.get(key,native),pointer)
            pointer+=amount
            require(pointer<2**31)
        emit(output,struct.pack('<I',len(metadata))+bytes(directory))
        for key,(entry,pos,size,native,digest) in ledger.items():
            block=read(source,pos,size)
            require(hashlib.sha256(block).digest()==digest)
            emit(output,prepared.get(key,block))
        require(header(source)==(total,metadata) and extent(output)==pointer)


LITERAL = re.compile(rb'(?:^\x19....|\xff\xfc\xfd|\x0e)\x0b([\x20-\x7e]{1,2048})\0\x32\0\0',re.S)


def english(condition):
    if not condition:
        raise FormatError("format","Expected fixed-position printable English message fields")


class Scenario:
    api_version=1
    format_id=PREFIX+'mes'
    version='1.0.0'

    def validate_config(self,config):
        english(isinstance(config,Mapping) and dict(config)==MES)

    def parse(self,raw,config):
        self.validate_config(config)
        english(type(raw) is bytes and 8<=len(raw)<=LIMIT)
        count,extra=struct.unpack_from('<II',raw)
        start=8+4*(count+extra)
        english(count<=10000 and extra<=10000 and start<=len(raw))
        pointers=[start+q for q in struct.unpack_from(f'<{count}I',raw,8)]
        fields=[]
        units=[]
        for i,(p,end) in enumerate(zip(pointers,pointers[1:]+[len(raw)])):
            english(p+6<=end<=len(raw) and raw[p:p+5]==b'\x19'+i.to_bytes(4,'big'))
            kind=raw[p+5]
            if kind not in (0x0b,0x32,0x33):
                continue
            hits=list(LITERAL.finditer(raw[p:end]))
            if len(hits)!=1:
                continue
            hit=hits[0]
            if hit[0][0]!={0x0b:0x19,0x32:0x0e,0x33:0xff}[kind]:
                continue
            value=hit[1]
            first=p+hit.start(1)
            if value.startswith(b'%') and value.endswith(b'%'):
                value=value[1:-1]
                first+=1
            if not value.strip() or b'%' in value or b'@' in value:
                continue
            fields.append((first,len(value)))
            units.append(Unit(f'message-{i:05d}',value.decode('ascii'),order=len(units)))
        return Document(self.format_id,raw,tuple(units),tuple(fields))

    def render(self,document,translations,config):
        english(type(document) is Document and isinstance(translations,Mapping))
        base=self.parse(document.raw,config)
        english(base==document and set(translations)<={u.key for u in base.units})
        body=bytearray(base.raw)
        for u,(position,width) in zip(base.units,base.state,strict=True):
            replacement=translations.get(u.key,u.source)
            if replacement==u.source:
                continue
            english(type(replacement) is str and len(replacement)==width and replacement.isascii()
                    and replacement.isprintable() and replacement.strip()
                    and not set(replacement).intersection('%@\\[]<>'))
            body[position:position+width]=replacement.encode('ascii')
        raw=bytes(body)
        check=self.parse(raw,config)
        english(check.state==base.state and [(u.key,u.source) for u in check.units]==
                [(u.key,translations.get(u.key,u.source)) for u in base.units])
        return raw


def verify_change(original,changed):
    codec=Scenario()
    before=codec.parse(original,MES)
    after=codec.parse(changed,MES)
    require(before.state==after.state and codec.render(before,{u.key:u.source for u in after.units},MES)==changed)


def setup(context):
    context.register_archive_codec(Archive())
    context.register_image_codec(Image())
    context.register_format(Scenario())

