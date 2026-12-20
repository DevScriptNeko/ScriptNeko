# SPDX-License-Identifier: GPL-3.0-only
"""Plain PF6 archives only. No script evaluation or encoded payload handling."""
from collections.abc import Mapping
import hashlib
import re
import struct
from scriptneko.sdk import ArchiveMember, ArchiveIndex, FormatError, Document, Unit, RasterImageCodec

PREFIX = "vn_artemis_pf6_plain:"
CONFIG = {"variant": "pf6-plain-ast20-en-cn"}
BLOCK = re.compile(r'(?ms)^[ \t]*en = \{[ \t]*\r?\n(.*?)^[ \t]*\},[ \t]*\r?\n[ \t]*cn = \{')
LABEL = re.compile(r'(?m)^[ \t]*name = \{"([^"]*)", "([^"]*)"\},\r?$')
FIELD = re.compile(r'(?m)^[ \t]*"([^"\\\r\n]+)",\r?$')
PNG = b'\x89PNG\r\n\x1a\n'


def require(valid):
    if not valid:
        raise FormatError("format", "Unsupported plain PF6 index, literal or payload")


class Messages:
    api_version = 1
    format_id = PREFIX + "english"
    version = "1.0.0"

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config)==CONFIG)

    def parse(self,raw,config):
        self.validate_config(config)
        require(type(raw) is bytes and len(raw)<=2**21 and raw.startswith(b'astver = 2.0\r\nast = {\r\n'))
        try:
            text=raw.decode('utf-8')
        except UnicodeError as exc:
            raise FormatError("encoding","Expected UTF-8 scenario") from exc
        units=[]
        spans=[]
        for i, block in enumerate(BLOCK.finditer(text)):
            fragment = block[1]
            name = LABEL.search(fragment)
            speaker = name[2].strip() if name else None
            if speaker and not speaker.strip(' ?？―-'):
                speaker = None
            for j, field in enumerate(FIELD.finditer(fragment)):
                if not field[1].strip():
                    continue
                require(len(field[1])<=4096 and len(units)<10000)
                units.append(Unit(f'en-{i:05d}-{j}',field[1],speaker=speaker,order=len(units)))
                spans.append((block.start(1)+field.start(1),block.start(1)+field.end(1)))
        return Document(self.format_id,raw,tuple(units),tuple(spans))

    def render(self,document,translations,config):
        require(type(document) is Document and isinstance(translations,Mapping))
        base=self.parse(document.raw,config)
        require(base==document and set(translations)<={u.key for u in base.units})
        raw=base.raw.decode('utf-8')
        chunks=[]
        cursor=0
        expected=[]
        for unit,(start,end) in zip(base.units,base.state,strict=True):
            new=translations.get(unit.key,unit.source)
            require(type(new) is str and 0<len(new)<=4096)
            if new!=unit.source:
                require(new.strip() and new.isprintable() and not set(new).intersection('"\\[]{}<>%#$@|'))
            chunks.extend([raw[cursor:start],new])
            cursor=end
            expected.append((unit.key,new,unit.speaker))
        output=(''.join(chunks)+raw[cursor:]).encode('utf-8')
        require([(u.key,u.source,u.speaker) for u in self.parse(output,config).units]==expected)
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
    require(11 <= total < 2**31)
    first = read(source,0,7)
    size = int.from_bytes(first[3:],'little')
    require(first[:3]==b"pf6" and 4<=size<=min(total-7,2**20))
    return total, first+read(source,7,size)


class Archive:
    api_version = 1
    codec_id = PREFIX + "pfs"
    version = "1.0.0"
    can_write = True

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config)==CONFIG)

    def inspect(self, source, config):
        self.validate_config(config)
        total, data = header(source)
        count = struct.unpack_from('<I',data,7)[0]
        require(count in (19,2290))
        cursor = 11
        members = []
        ledger = {}
        extents = []
        for i in range(count):
            require(cursor+4<=len(data))
            n = struct.unpack_from('<I',data,cursor)[0]
            cursor += 4
            require(1<=n<=1024 and cursor+n+12<=len(data))
            path = data[cursor:cursor+n]
            cursor += n
            flag, start, size = struct.unpack_from('<III',data,cursor)
            cursor += 12
            require(flag==0 and len(data)<=start<=start+size<=total)
            extents.append((start,start+size))
            if path.lower().endswith(b'.png'):
                ext='.png'
            elif path.startswith(b'script\\') and path.endswith(b'.ast'):
                ext='.ast'
            else:
                continue
            require(1<=size<=2**26)
            payload=read(source,start,size)
            if ext=='.png':
                require(payload.startswith(PNG))
            elif b'en = {' not in payload:
                continue
            else:
                require(Messages().parse(payload,CONFIG).units)
            key=f'entry-{i:05d}'
            members.append(ArchiveMember(key,key+ext,size))
            ledger[key]=(cursor-8,start,size,hashlib.sha256(payload).digest(),ext)
        extents.sort()
        require(all(a[1]<=b[0] for a,b in zip(extents,extents[1:])))
        require(len(data)-cursor==16+8*count and struct.unpack_from('<I',data,cursor)[0]==count+1)
        require(len(members)=={19:10,2290:1890}[count])
        return ArchiveIndex(self.codec_id,tuple(members),(total,data,ledger))

    def read_member(self, source, index, key, output, config):
        self.validate_config(config)
        require(type(index) is ArchiveIndex and index.codec_id==self.codec_id)
        total,data,ledger=index.state
        require(header(source)==(total,data) and key in ledger and output is not source and extent(output)==0)
        pos,start,size,digest,ext=ledger[key]
        require(0<=pos<=len(data)-8 and 0<size<=2**26 and (start,size)==struct.unpack_from('<II',data,pos))
        payload=read(source,start,size)
        require(hashlib.sha256(payload).digest()==digest)
        emit(output,payload)

    def rebuild(self, source, index, replacements, output, config):
        require(self.inspect(source,config)==index and source is not output and extent(output)==0)
        total,data,ledger=index.state
        require(isinstance(replacements,Mapping) and set(replacements)<=set(ledger))
        # Retain original gaps, physical payloads and index suffix. Append edited members.
        new=bytearray(data)
        end=total
        changed=[]
        for key in sorted(replacements):
            stream=replacements[key]
            require(stream is not source and stream is not output)
            pos,start,size,digest,ext=ledger[key]
            n=extent(stream)
            require(1<=n<=2**26 and end+n<2**31)
            body=read(stream,0,n)
            if hashlib.sha256(body).digest()==digest:
                continue
            if ext=='.ast':
                before=Messages().parse(read(source,start,size),CONFIG)
                after=Messages().parse(body,CONFIG)
                require(Messages().render(before,{u.key:u.source for u in after.units},CONFIG)==body)
            else:
                require(body.startswith(PNG) and body[:24]==read(source,start,24))
            struct.pack_into('<II',new,pos,end,n)
            end+=n
            changed.append((stream,n,hashlib.sha256(body).digest()))
        emit(output,bytes(new))
        for pos in range(len(data),total,65536):
            emit(output,read(source,pos,min(total-pos,65536)))
        for stream,n,digest in changed:
            body=read(stream,0,n)
            require(hashlib.sha256(body).digest()==digest)
            emit(output,body)


def setup(context):
    context.register_format(Messages())
    context.register_archive_codec(Archive())
    context.register_image_codec(RasterImageCodec(PREFIX+"png",version="1.0.0"))

