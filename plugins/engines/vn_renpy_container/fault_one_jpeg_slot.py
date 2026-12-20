# SPDX-License-Identifier: GPL-3.0-only
"""Edit the fingerprinted Fault One JPEG-name slots with lossless PNG pixels."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import Struct,pack,unpack_from
from zlib import compress,crc32

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec, decode_png_rgba


CODEC = 'vn_renpy_container:fault-one-jpeg-slot'
CONFIG = {'variant':'fault-one-69913-rgb-jpeg-slots-v1'}
PNG = b'\x89PNG\r\n\x1a\n'
METADATA = b'snJp'
PART = Struct('>BH')
ICC = b'ICC_PROFILE\0'
ICC_SHAS = {'9bd7df381bb11d355a91dd53dd53310bb9144abadfcf4f3ce45dcd648a3bc88a',
            'f306f1d2d4113f50da8d7f6aa4fb62d04904b4f856f94e4f173e8aa5b53a24c9'}
LIMIT = 1024*1024


def require(ok,message):
    if not ok:
        raise GameAssetError('metadata',message)


def marker_id(name):
    if name=='COM':
        return 0xfe
    if name.startswith('APP') and name[3:].isdecimal() and int(name[3:])<=15:
        return 0xe0+int(name[3:])
    raise GameAssetError('metadata','Unexpected Fault JPEG application marker')


def read_parts(blob):
    require(len(blob)<=LIMIT,'Fault JPEG metadata exceeds its bound')
    position = 0
    while position < len(blob):
        require(len(blob)-position>=PART.size,'Truncated Fault JPEG metadata header')
        marker,length = PART.unpack_from(blob,position)
        end = position+PART.size+length
        require((0xe0<=marker<=0xef or marker==0xfe) and end<=len(blob),'Invalid Fault JPEG metadata record')
        yield marker,blob[position+PART.size:end]
        position = end


def embedded_profile(parts, fingerprints=ICC_SHAS):
    icc = [data[len(ICC):] for marker,data in parts if marker==0xe2 and data.startswith(ICC)]
    if not icc:
        return b''
    require(all(len(data)>2 and data[1]==len(icc) for data in icc),'Malformed Fault JPEG ICC segments')
    rows = {data[0]:data[2:] for data in icc}
    require(len(rows)==len(icc) and sorted(rows)==list(range(1,len(icc)+1)),'Duplicate or missing Fault JPEG ICC segments')
    profile = b''.join(rows[number] for number in sorted(rows))
    require(sha256(profile).hexdigest() in fingerprints,'Unexpected Fault JPEG color profile')
    return profile


def png_metadata(raw):
    position = len(PNG)
    selected = {}
    while position+12<=len(raw):
        length,kind = unpack_from('>I4s',raw,position)
        end = position+12+length
        require(end<=len(raw),'Truncated Fault image chunk')
        if kind in (METADATA,b'iCCP'):
            require(kind not in selected and length<=LIMIT,'Duplicate or oversized Fault image metadata')
            selected[kind] = raw[position+8:end-4]
        position = end
        if kind==b'IEND':
            require(position==len(raw),'Unexpected trailing Fault image bytes')
            return selected
    raise GameAssetError('metadata','Fault image lacks a complete PNG end chunk')


def profile_bytes(profile):
    return b'Fault original sRGB\0\0'+compress(profile)


def metadata(raw, fingerprints=ICC_SHAS):
    if raw.startswith(PNG):
        stored = png_metadata(raw)
        markers = stored.get(METADATA,b'')
        color = embedded_profile(tuple(read_parts(markers)), fingerprints)
        expected = profile_bytes(color) if color else b''
        require(stored.get(b'iCCP',b'')==expected,'Fault PNG color profile differs from preserved JPEG metadata')
        return markers,color
    try:
        with Image.open(BytesIO(raw)) as image:
            require(image.format=='JPEG' and image.mode=='RGB' and image.getexif().get(274) in (None,1),
                    'Fault JPEG requires RGB and an unchanged orientation')
            markers = b''.join(PART.pack(marker_id(name),len(data))+data for name,data in image.applist)
            color = embedded_profile(tuple(read_parts(markers)), fingerprints)
            require((image.info.get('icc_profile') or b'')==color,'Fault JPEG color segments do not match the decoded profile')
            return markers,color
    except (OSError,ValueError) as error:
        raise GameAssetError('metadata','Fault JPEG metadata could not be read') from error


def chunk(kind,body):
    return pack('>I',len(body))+kind+body+pack('>I',crc32(kind+body)&0xffffffff)


class FaultOneJpegSlot:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC
    can_write = True
    parallel_decode = True
    config = CONFIG
    fingerprints = ICC_SHAS
    max_pixels = 10_000_000

    def __init__(self):
        self.raster = RasterImageCodec(self.codec_id)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or config != self.config:
            raise GameAssetError('config','Select the exact Fault One JPEG slot')

    def decode(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes:
            raise GameAssetError('image','Expected the native Fault One JPEG or PNG bytes')
        encoding = 'png' if raw.startswith(PNG) else 'jpeg'
        result = self.raster.decode(raw,{'format':encoding})
        metadata(raw, self.fingerprints)
        return result

    def encode(self,document,replacements,config):
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping):
            raise GameAssetError('contract','Expected a Fault One source image and PNG replacements')
        original = self.decode(document.raw,config)
        if original!=document or replacements.keys()-{frame.frame_id for frame in original.frames}:
            raise GameAssetError('contract','Fault One image snapshot or replacement identity changed')
        changes = []
        for frame in original.frames:
            replacement = replacements.get(frame.frame_id)
            if replacement is None or replacement==frame.png:
                continue
            w,h,pixels = decode_png_rgba(replacement)
            if (w,h)!=(frame.width,frame.height) or pixels[3::4].count(255)!=w*h:
                raise GameAssetError('geometry','Fault One JPEG replacements must be opaque and retain their dimensions')
            if pixels!=decode_png_rgba(frame.png)[2]:
                changes.append((frame,pixels))
        if not changes:
            return document.raw
        with Image.open(BytesIO(document.raw)) as saved,saved.convert('RGB') as canvas,BytesIO() as encoded:
            if canvas.width*canvas.height>self.max_pixels:
                raise GameAssetError('limit','Fault One source image exceeds its measured canvas bound')
            for frame,pixels in changes:
                with Image.frombytes('RGBA',(frame.width,frame.height),pixels) as tile:
                    canvas.paste(tile,(frame.state['x'],frame.state['y']))
            canvas.info.clear()
            canvas.save(encoded,format='PNG',compress_level=1)
            raw = encoded.getvalue()
            w,h = canvas.size
            with canvas.convert('RGBA') as visible:
                expected = visible.tobytes()
        markers,color = metadata(document.raw, self.fingerprints)
        prefix = chunk(b'iCCP',profile_bytes(color)) if color else b''
        appendix = chunk(METADATA,markers) if markers else b''
        result = raw[:33]+prefix+raw[33:-12]+appendix+raw[-12:]
        require(metadata(result, self.fingerprints)==(markers,color) and decode_png_rgba(result,atlas=True)==(w,h,expected),
                'Fault One decoded pixels or original JPEG metadata changed')
        return result


class FaultTwoJpegSlot(FaultOneJpegSlot):
    codec_id = 'vn_renpy_container:fault-two-jpeg-slot'
    config = {'variant': 'fault-two-69913-rgb-jpeg-slots-v1'}
    fingerprints = frozenset(('2b3aa1645779a9e634744faf9b01e9102b0c9b88fd6deced7934df86b949af7e', 'f9797740380d01894101d5149b360c30ca1981b6371842c8e1c3c295186a1696'))
    max_pixels = 16_593_120
