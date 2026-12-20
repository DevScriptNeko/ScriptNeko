"""Four exact fixed-size RGB slots in the unsigned Umineko Answer Arcs launcher."""

# SPDX-License-Identifier: GPL-3.0-only
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from os import fstat
from os.path import samestat
from struct import pack,pack_into,unpack_from
from zlib import crc32

from PIL import Image
from plugins.vn_highway_windows_shell.plugin import PNG,PADDING,chunks
from plugins.vn_nknoevl_extra.pe_resources import checksum
from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,ImageDocument,ImageFrame,decode_png_rgba,encode_rgba_png

OWNER = 'vn_umineko_answer_arcs_windows_shell'
ARCHIVE = f'{OWNER}:fixed-rt-icon-archive'
IMAGE = f'{OWNER}:fixed-icon-rgb'
VARIANT = 'umineko-answer-arcs-windows-pe32-fixed-icons-v1'
FILENAME = 'Umineko5to8.exe'
SIZE = 8_638_201
STOCK = 'bd9176c92404c45a79e9c2a05aeb57c7e62a4f9091673cfa0895bb4a9751dad7'
MASKED = 'c4b8d737fe64a7f5e7ae23699c8f731d367628f556347999a66e73057a5747e5'
CHECKSUM = 216
PNG_BYTES = 89_323
STREAM_CHUNK = 8 * 1024**2
SLOTS = {
    'icon-1': (256,3_715_448,PNG_BYTES,'9e738eb13b48edd875a4ba7567f244c957b93df16e807a4cbe279a85668cc42e',
               'c842e970a05996d1464ad7c083a3163de5eb2e65ea861854beaec9dc46759a73'),
    'icon-2': (48,3_804_772,9_832,'915945227abcdccd8d084650f523f0e0c546909836f30a956cf599f99c614469',
               'fb8352277772ae873b677397779e1523beb0f6c64a09dddf9d2b7b0e5e46c17b'),
    'icon-3': (32,3_814_604,4_392,'95f7c4b123e8dea021abd90099bcb45c341c28d4a1a8250cc49a485136339d7b',
               '5f76a44e117060e2809f5a4dfd40b80d2827efde7ef23f9ae55660e59b02a576'),
    'icon-4': (16,3_818_996,1_128,'3bad68fb34bd125c05b0f14c86a2e5a63f906098649845438a149bf495389a62',
               'be5cf58fa004ff9b961b247d487078243d1975d3976c9e298c73c7053334e757'),
}
BY_LENGTH = {row[2]:row for row in SLOTS.values()}
MEMBERS = tuple(ArchiveMember(key,f'ICON/{key[5:]}/1033',row[2]) for key,row in SLOTS.items())
MUTABLE = ((CHECKSUM,CHECKSUM+4),*((offset,offset+size) for _,offset,size,_,_ in SLOTS.values()))


def require(value,message,code='variant'):
    if not value:
        raise GameAssetError(code,message)


def source_read(stream,limit):
    old=stream.tell()
    try:
        stream.seek(0)
        remaining = limit + 1
        parts = []
        while remaining:
            part = stream.read(min(remaining, STREAM_CHUNK))
            if not part:
                break
            parts.append(part)
            remaining -= len(part)
        return b''.join(parts)
    finally:
        stream.seek(old)


def alias(first,second):
    if first is second:
        return True
    try:
        return samestat(fstat(first.fileno()),fstat(second.fileno()))
    except (AttributeError,OSError,ValueError):
        return False


def snapshot(raw):
    require(type(raw) is bytes and len(raw) in BY_LENGTH,'Launcher icon resource size differs.','geometry')
    side,_,_,metadata_pin,alpha_pin=BY_LENGTH[len(raw)]
    if side==256:
        metadata=b''.join(row for kind,row in chunks(raw) if kind not in {b'IDAT',b'IEND',PADDING})
        w,h,pixels=decode_png_rgba(raw)
        require((w,h)==(side,side),'Launcher PNG geometry must stay 256 × 256.','geometry')
    else:
        end=40+side*side*4
        require(unpack_from('<IiiHHI',raw)==(40,side,2*side,1,32,0),'Launcher DIB header differs.')
        metadata=raw[:40]+raw[end:]
        with Image.frombytes('RGBA',(side,side),raw[40:end],'raw','BGRA',0,-1) as picture:
            pixels=picture.tobytes()
    require(sha256(metadata).hexdigest()==metadata_pin,'Launcher icon metadata or AND mask differs.')
    require(sha256(pixels[3::4]).hexdigest()==alpha_pin,'Launcher icon alpha must remain fixed.','alpha')
    return side,pixels


def make_png(original,pixels):
    with Image.frombytes('RGBA',(256,256),pixels) as picture:
        stream=BytesIO()
        picture.save(stream,'PNG',optimize=True)
    encoded=b''.join(chunk for name,chunk in chunks(stream.getvalue()) if name==b'IDAT')
    stock=chunks(original)
    parts=[PNG]
    inserted=False
    for name,row in stock[:-1]:
        if name==b'IDAT':
            if not inserted:
                parts.append(encoded)
                inserted=True
        elif name!=PADDING:
            parts.append(row)
    end=stock[-1][1]
    gap=PNG_BYTES-sum(map(len,parts))-len(end)
    require(gap==0 or 12<=gap<PNG_BYTES,
            'The 256 × 256 RGB edit cannot be stored in its fixed 89,323-byte PNG resource. Use a more compressible design.',
            'limit')
    if gap:
        data=PADDING+bytes(gap-12)
        parts.append(pack('>I',gap-12)+data+pack('>I',crc32(data)))
    return b''.join((*parts,end))


def validate_executable(raw):
    require(type(raw) is bytes and len(raw)==SIZE,'Expected the exact unsigned Answer Arcs launcher size.','edition')
    protected=bytearray(raw)
    for first,end in MUTABLE:
        protected[first:end]=bytes(end-first)
    require(sha256(protected).hexdigest()==MASKED,'Launcher bytes outside the four original icon slots or checksum differ.','edition')
    expected,=unpack_from('<I',raw,CHECKSUM)
    require(expected==checksum(raw,CHECKSUM),'Launcher PE checksum is invalid.','checksum')
    for _,offset,count,_,_ in SLOTS.values():
        snapshot(raw[offset:offset+count])


class AnswerArcsIcon:
    api_version,version,codec_id,can_write = 1,'1.0.0',IMAGE,True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)=={'variant':VARIANT},
                'Choose the exact unsigned Answer Arcs launcher icon recipe.','config')

    def decode(self, raw, config):
        self.validate_config(config)
        side,pixels=snapshot(raw)
        frame=ImageFrame('icon',encode_rgba_png(side,side,pixels),side,side)
        return ImageDocument(self.codec_id,raw,(frame,),pixels)

    def encode(self, document, replacements, config):
        require(type(document) is ImageDocument and isinstance(replacements,Mapping) and not set(replacements)-{'icon'},
                'Expected a verified icon and its replacement.','contract')
        stock=self.decode(document.raw,config)
        require(stock==document,'Launcher icon snapshot differs.','snapshot')
        if 'icon' not in replacements:
            return stock.raw
        w,h,pixels=decode_png_rgba(replacements['icon'])
        require(w==h==stock.frames[0].width,'Launcher icon geometry must remain fixed.','geometry')
        require(pixels[3::4]==stock.state[3::4],'Launcher icon alpha must remain fixed.','alpha')
        if pixels==stock.state:
            return stock.raw
        if w==256:
            output=make_png(stock.raw,pixels)
        else:
            with Image.frombytes('RGBA',(w,h),pixels) as picture:
                output=stock.raw[:40]+picture.tobytes('raw','BGRA',0,-1)+stock.raw[40+w*h*4:]
        require(snapshot(output)==(w,pixels),'Launcher icon did not round-trip.','verify')
        return output


class AnswerArcsArchive:
    api_version,version,codec_id,can_write = 1,'1.0.0',ARCHIVE,True

    validate_config=staticmethod(AnswerArcsIcon.validate_config)

    def inspected(self, source, config):
        self.validate_config(config)
        raw=source_read(source,SIZE)
        validate_executable(raw)
        return raw,ArchiveIndex(self.codec_id,MEMBERS,sha256(raw).digest())

    def inspect(self, source, config):
        return self.inspected(source,config)[1]

    def captured(self,source,index,config):
        raw,fresh=self.inspected(source,config)
        require(index==fresh,'Launcher bytes or the captured index changed.','snapshot')
        return raw,fresh

    def read_member(self,source,index,member_key,output,config):
        raw,_=self.captured(source,index,config)
        require(member_key in SLOTS,'Unknown launcher icon.','member')
        require(not alias(source,output) and output.tell()==0,'Choose an independent empty icon output.','contract')
        _,offset,size,_,_=SLOTS[member_key]
        require(output.write(raw[offset:offset+size])==size,'Could not write the complete icon.','output')

    def rebuild(self,source,index,replacements,output,config):
        raw,fresh=self.captured(source,index,config)
        require(fresh.state.hex()==STOCK,'Rebuild requires the exact original unsigned launcher.','edition')
        require(isinstance(replacements,Mapping) and not set(replacements)-SLOTS.keys(),
                'Select only known launcher icons.','contract')
        require(not alias(source,output) and output.tell()==0 and not any(alias(output,stream) for stream in replacements.values()),
                'Choose an independent empty launcher output.','contract')
        changed=bytearray(raw)
        for key,stream in replacements.items():
            _,offset,size,_,_=SLOTS[key]
            body=source_read(stream,size)
            require(len(body)==size,'Launcher icon must remain in its fixed resource slot.','geometry')
            snapshot(body)
            changed[offset:offset+size]=body
        pack_into('<I',changed,CHECKSUM,checksum(changed,CHECKSUM))
        output_bytes=bytes(changed)
        validate_executable(output_bytes)
        for offset in range(0, SIZE, STREAM_CHUNK):
            part = output_bytes[offset:offset+STREAM_CHUNK]
            require(output.write(part)==len(part),'Could not write the complete launcher.','output')


def setup(context):
    context.register_archive_codec(AnswerArcsArchive())
    context.register_image_codec(AnswerArcsIcon())
