# SPDX-License-Identifier: GPL-3.0-only
"""Bounded RGB editing for Highway Blossoms' pinned, unsigned Windows launcher."""

from dataclasses import dataclass
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import iter_unpack, pack, pack_into, unpack_from
from zlib import crc32

from PIL import Image
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


VARIANT = 'highway-180224-pe64-launcher-icons-v1'
ARCHIVE = 'vn_highway_windows_shell:exact-pe64-launcher-icons'
IMAGE = 'vn_highway_windows_shell:fixed-launcher-icon-rgb'
CHECKSUM = 208
SIZE = 180224
MASKED = '1b01ec65accdde69107901ccb40de89613f96f4f96033339d440f83377ba92b3'
PNG = b'\x89PNG\r\n\x1a\n'
PADDING = b'npAD'
# Geometry, fixed carrier span, invariant metadata, and decoded alpha.
FRAMES = {
    'ICON/1/1033': (256,15664,89182,'8b7bcfe9066a1c2f2e4a6e6eb52e4c70585a0f9cf432f6683f925671b87b9e0c',
        '73fb4af51a9a8ad554ebada51f77dea4da50c47fadccedb258bad837d8f2d67f'),
    'ICON/2/1033': (128,104846,69672,'0e8f5daa5fbc2922124415a5d2ec262d7dc6ad002458ace020ece81b2e9a7691',
        '165cd5b7aa7981653bc41e12053170a464f85c5cf8b5e30503477a3f3fd23461'),
    'ICON/3/1033': (32,174518,4392,'4f6ee72d4969210ff2c266801199f7ddd1221e605050367319a0edc919a90057',
        '1dd4bf0b91691f9d1b5f31f151983e24383ca91f317b31a66223ed9bdbb7d2d9'),
    'ICON/4/1033': (16,178910,1128,'90b6a6442c91fa54d58a6a3f55335845e27094557cf8069e79e45b1082cfa800',
        '21a170238baba7ebf66fcfb2d0b36966385ba2c6a36ebbaef1cc08ea3fda905e'),
}
BY_LENGTH = {row[2]:row for row in FRAMES.values()}


def checksum(raw, at):
    total = sum(word for word, in iter_unpack('<H', raw[:at] + raw[at + 4:]))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return total + len(raw)


def need(condition,message,code='variant'):
    if not condition:
        raise GameAssetError(code,message)


def chunks(data):
    need(data.startswith(PNG),'Expected a PNG resource')
    offset=8
    result=[]
    while offset<len(data):
        need(offset+12<=len(data),'Truncated PNG chunk')
        size,name=unpack_from('>I4s',data,offset)
        end=offset+12+size
        need(end<=len(data) and crc32(data[offset+4:end-4])==unpack_from('>I',data,end-4)[0],
             'PNG chunk extent or CRC differs')
        notice=data[offset:end]
        result.append((name,notice))
        offset=end
    need(result and result[0][0]==b'IHDR' and result[-1][0]==b'IEND'
         and sum(name==b'IHDR' for name,_ in result)==sum(name==b'IEND' for name,_ in result)==1,
         'Unexpected launcher PNG chunk order')
    padding=[row for i,(name,row) in enumerate(result) if name==PADDING and i==len(result)-2]
    need(len(padding)==sum(name==PADDING for name,_ in result) and all(not any(row[8:-4]) for row in padding),
         'Unexpected launcher PNG padding')
    return result


def snapshot(raw):
    need(type(raw) is bytes and len(raw) in BY_LENGTH,'Launcher icon resource size differs')
    side,_,_,meta_hash,alpha_hash=BY_LENGTH[len(raw)]
    if side==256:
        chain=chunks(raw)
        metadata=b''.join(row for kind,row in chain if kind not in {b'IDAT',b'IEND',PADDING})
        width,height,pixels=decode_png_rgba(raw)
        need((width,height)==(side,side),'Launcher PNG geometry differs','geometry')
    else:
        edge=40+side*side*4
        metadata=raw[:40]+raw[edge:]
        need(unpack_from('<IIIHHI',raw)==(40,side,2*side,1,32,0),'Launcher DIB layout differs','geometry')
        with Image.frombytes('RGBA',(side,side),raw[40:edge],'raw','BGRA',0,-1) as picture:
            pixels=picture.tobytes()
    need(sha256(metadata).hexdigest()==meta_hash,'Launcher icon metadata or AND mask changed')
    need(sha256(pixels[3::4]).hexdigest()==alpha_hash,'Launcher icon alpha must remain fixed','alpha')
    return side,pixels


def encode_png_slot(original,pixels):
    with Image.frombytes('RGBA',(256,256),pixels) as picture:
        packed=BytesIO()
        picture.save(packed,'PNG',optimize=True)
    original_chain=chunks(original)
    replacement=b''.join(row for kind,row in chunks(packed.getvalue()) if kind==b'IDAT')
    body=bytearray(PNG)
    inserted=False
    for kind,row in original_chain[:-1]:
        if kind==b'IDAT':
            if not inserted:
                body.extend(replacement)
                inserted=True
        elif kind!=PADDING:
            body.extend(row)
    end=original_chain[-1][1]
    gap=len(original)-len(body)-len(end)
    need(gap==0 or 12<=gap<=32*1024,'Edited launcher PNG exceeds its fixed resource slot','limit')
    if gap:
        payload=PADDING+bytes(gap-12)
        body.extend(pack('>I',gap-12)+payload+pack('>I',crc32(payload)))
    body.extend(end)
    return bytes(body)


class HighwayLauncherIcon:
    api_version,version,codec_id,can_write = 1,'1.0.0',IMAGE,True

    @staticmethod
    def validate_config(config):
        need(config=={'variant':VARIANT},'Expected the exact Highway launcher icon recipe','config')

    def decode(self, raw, config):
        self.validate_config(config)
        side,pixels=snapshot(raw)
        frame=ImageFrame('icon',encode_rgba_png(side,side,pixels),side,side)
        return ImageDocument(self.codec_id,raw,(frame,),pixels)

    def encode(self, document, replacements, config):
        old=self.decode(document.raw,config)
        need(document==old and not set(replacements)-{'icon'},'Launcher graphic snapshot differs','snapshot')
        if 'icon' not in replacements:
            return old.raw
        width,height,pixels=decode_png_rgba(replacements['icon'])
        side=old.frames[0].width
        need((width,height)==(side,side),'Launcher icon geometry must remain fixed','geometry')
        need(pixels[3::4]==old.state[3::4],'Launcher icon alpha must remain fixed','alpha')
        if pixels==old.state:
            return old.raw
        if side==256:
            target=encode_png_slot(old.raw,pixels)
        else:
            edge=40+4*side*side
            with Image.frombytes('RGBA',(side,side),pixels) as picture:
                body=picture.tobytes('raw','BGRA',0,-1)
            target=old.raw[:40]+body+old.raw[edge:]
        need(snapshot(target)==(side,pixels),'Launcher icon did not round-trip','verify')
        return target


@dataclass(frozen=True)
class State:
    sha256: str


class HighwayLauncherArchive:
    api_version,version,codec_id,can_write = 1,'1.0.0',ARCHIVE,True

    validate_config=staticmethod(HighwayLauncherIcon.validate_config)

    def inspect(self, source, config):
        self.validate_config(config)
        position=source.tell()
        source.seek(0)
        data=source.read(SIZE+1)
        source.seek(position)
        need(len(data)==SIZE,'Unexpected Highway launcher size')
        protected=bytearray(data)
        protected[CHECKSUM:CHECKSUM+4]=bytes(4)
        members=[]
        for i,(name,(_,offset,count,_,_)) in enumerate(FRAMES.items()):
            snapshot(data[offset:offset+count])
            protected[offset:offset+count]=bytes(count)
            members.append(ArchiveMember(f'icon-{i}',name,count,(offset,count)))
        # Pins the PE32+ header including the empty certificate directory, resources/groups and all code.
        need(sha256(protected).hexdigest()==MASKED and unpack_from('<I',data,CHECKSUM)[0]==checksum(data,CHECKSUM),
             'Unqualified executable layout or checksum')
        return ArchiveIndex(self.codec_id,tuple(members),State(sha256(data).hexdigest()))

    def read_member(self, source, index, key, destination, config):
        need(self.inspect(source,config)==index,'Launcher source or index changed','snapshot')
        need(destination.tell()==0,'Launcher member output must be empty','contract')
        matches=[row.state for row in index.members if row.key==key]
        need(len(matches)==1,'Unknown launcher resource','member')
        offset,count=matches[0]
        source.seek(offset)
        destination.write(source.read(count))

    def rebuild(self, source, index, replacements, destination, config):
        need(self.inspect(source,config)==index,'Launcher source or index changed','snapshot')
        need(isinstance(replacements,Mapping) and destination.tell()==0,
             'Launcher rebuild requires independent member streams and an empty output','contract')
        need(set(replacements)<={row.key for row in index.members},'Unknown launcher resource','member')
        source.seek(0)
        changed=bytearray(source.read(SIZE))
        for member in index.members:
            if member.key in replacements:
                offset,count=member.state
                stream=replacements[member.key]
                position=stream.tell()
                stream.seek(0)
                revised=stream.read(count+1)
                stream.seek(position)
                need(len(revised)==count,'Replacement launcher icon length must remain fixed','limit')
                snapshot(revised)
                changed[offset:offset+count]=revised
        pack_into('<I',changed,CHECKSUM,checksum(changed,CHECKSUM))
        fresh=self.inspect(BytesIO(changed),config)
        need(fresh.members==index.members,'Launcher resources changed geometry','verify')
        destination.write(changed)


def setup(context):
    context.register_archive_codec(HighwayLauncherArchive())
    context.register_image_codec(HighwayLauncherIcon())
