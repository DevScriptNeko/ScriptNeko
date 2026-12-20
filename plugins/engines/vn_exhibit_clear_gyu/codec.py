# SPDX-License-Identifier: GPL-3.0-only
"""Exact clear indexed GYU authoring for explicitly whitelisted loose files."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct, iter_unpack, pack, pack_into

from PIL import Image

from . import lzss
from .roster import GYU_FILES
from scriptneko.sdk import (FormatError, GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)


HEADER = Struct('<4sHH7I')
MAX_CARRIER = 4 * 1024**2
MAX_PIXELS = 1024 * 1024
MODES = (0x0100, 0x0400)
FRAME = 'image'


@dataclass(frozen=True)
class NativeImage:
    flags: int
    mode: int
    width: int
    height: int
    stride: int
    entries: int
    palette_bytes: bytes
    packed_pixels: bytes
    alpha_payload: bytes
    plane: bytes
    indexes: bytes
    rgba: bytes


def expand(data, size, compressed):
    if not compressed:
        if len(data)!=size:
            raise GameAssetError('size','Native GYU plane length differs.')
        return data
    try:
        return lzss.unpack(pack('<I',size)+data,maximum=MAX_PIXELS)
    except FormatError as error:
        raise GameAssetError('lzss','Native GYU plane is not valid clear LZSS.') from error


def visible_plane(raw, width, height, stride):
    return b''.join(raw[start:start+width] for start in range((height-1)*stride,-1,-stride))


def colors(data):
    return tuple((red,green,blue) for blue,green,red,_ in iter_unpack('4B',data))


def read_clear_image(raw):
    if type(raw) is not bytes or not HEADER.size<len(raw)<=MAX_CARRIER:
        raise GameAssetError('size','Native GYU carrier length exceeds its bound.')
    signature,flags,mode,marker,bpp,width,height,color_size,alpha_size,entries = HEADER.unpack_from(raw)
    if signature!=b'GYU\x1a' or marker!=0xffffffff or mode not in MODES or flags not in (0,1,3) or bpp!=8:
        raise GameAssetError('variant','Select only the admitted clear indexed GYU revision.')
    stride = (width+3)&~3
    if not 0<width<=4096 or not 0<height<=4096 or stride*height>MAX_PIXELS or not 1<=entries<=256:
        raise GameAssetError('geometry','Native indexed GYU geometry exceeds its admitted bound.')
    end_palette = HEADER.size + 4*entries
    start_alpha = end_palette + color_size
    if color_size == 0 or start_alpha+alpha_size != len(raw):
        raise GameAssetError('size','Native GYU data sections do not match their declared lengths.')
    palette = raw[HEADER.size:end_palette]
    packed = raw[end_palette:start_alpha]
    alpha_payload = raw[start_alpha:]
    plane = expand(packed,stride*height,mode==0x0400)
    indexes = visible_plane(plane,width,height,stride)
    if max(indexes)>=entries:
        raise GameAssetError('palette','Native GYU index is outside the supplied palette.')
    alpha = None
    if alpha_payload:
        apl = expand(alpha_payload,stride*height,alpha_size!=stride*height)
        alpha = visible_plane(apl,width,height,stride)
        if flags!=3:
            alpha = alpha.translate(bytes(min(value*16,255) for value in range(256)))
    with Image.frombytes('P',(width,height),indexes) as image:
        image.putpalette(bytes(channel for rgb in colors(palette) for channel in rgb))
        with image.convert('RGBA') as decoded:
            if alpha is not None:
                with Image.frombytes('L',(width,height),alpha) as mask:
                    decoded.putalpha(mask)
            rgba = decoded.tobytes()
    return NativeImage(flags,mode,width,height,stride,entries,palette,packed,alpha_payload,plane,indexes,rgba)


def survivor_slots(original, desired):
    palette = list(colors(original.palette_bytes))
    usage = Counter(original.indexes)
    assigned = {}
    available = sorted(range(original.entries),key=lambda slot:(-usage[slot],slot))
    for slot in available:
        color = palette[slot]
        if color in desired and color not in assigned:
            assigned[color] = slot
    occupied = set(assigned.values())
    free = [slot for slot in reversed(available) if slot not in occupied]
    edits = bytearray(original.palette_bytes)
    for color in sorted(desired-assigned.keys()):
        slot = free.pop(0)
        assigned[color] = slot
        palette[slot] = color
        edits[4*slot:4*slot+3] = bytes(reversed(color))
    return palette, assigned, bytes(edits)


def amend_palette(original, rgba):
    if rgba[3::4] != original.rgba[3::4]:
        raise GameAssetError('alpha','Preserve the original GYU alpha values.')
    desired = set()
    for pos, (red,green,blue,alpha) in enumerate(iter_unpack('4B',rgba)):
        target = (red,green,blue)
        if alpha==0 and target != tuple(original.rgba[4*pos:4*pos+3]):
            raise GameAssetError('hidden_color','Preserve the original GYU colors of fully transparent pixels.')
        desired.add(target)
        if len(desired)>original.entries:
            raise GameAssetError('palette','The replacement uses more colors than the original GYU palette can fit.')
    palette, canonical, palette_bytes = survivor_slots(original,desired)
    indexes = bytearray(original.indexes)
    for pos, (red,green,blue,_) in enumerate(iter_unpack('4B',rgba)):
        target = (red,green,blue)
        if target != palette[indexes[pos]]:
            indexes[pos] = canonical[target]
    return palette_bytes,bytes(indexes)


def write_clear_image(raw, original, rgba):
    if len(rgba)!=len(original.rgba):
        raise GameAssetError('geometry','Preserve the original GYU dimensions.')
    if rgba==original.rgba:
        return raw
    palette, indexes = amend_palette(original,rgba)
    packed = original.packed_pixels
    if indexes!=original.indexes:
        plane = bytearray(original.plane)
        for row in range(original.height):
            src = row*original.width
            dst = (original.height-1-row)*original.stride
            plane[dst:dst+original.width] = indexes[src:src+original.width]
        packed = lzss.pack(bytes(plane),maximum=MAX_PIXELS)[4:] if original.mode==0x0400 else bytes(plane)
    header = bytearray(raw[:HEADER.size])
    pack_into('<I',header,0x18,len(packed))
    output = bytes(header)+palette+packed+original.alpha_payload
    return output


def byte_layout(original, reopened):
    def padding(record):
        return b''.join(record.plane[start+record.width:start+record.stride]
                        for start in range(0,len(record.plane),record.stride))

    return (original.flags,original.mode,original.width,original.height,original.entries)==(
            reopened.flags,reopened.mode,reopened.width,reopened.height,reopened.entries) and (
        original.palette_bytes[3::4]==reopened.palette_bytes[3::4]
        and original.alpha_payload==reopened.alpha_payload and padding(original)==padding(reopened))


def layout_digest(raw, state):
    """The host decodes rebuilt bytes, so bind the immutable native planes independently."""
    digest = sha256(raw[:0x18] + raw[0x1c:HEADER.size])
    digest.update(state.palette_bytes[3::4])
    digest.update(state.alpha_payload)
    for start in range(0,len(state.plane),state.stride):
        digest.update(state.plane[start+state.width:start+state.stride])
    if 0 in state.rgba[3::4]:
        digest.update(bytes(component for red,green,blue,alpha in iter_unpack('4B',state.rgba)
                            if not alpha for component in (red,green,blue)))
    return digest.hexdigest()


class ClearGyuPalette:
    api_version = 1
    codec_id = 'vn_exhibit_clear_gyu:fixed-palette'
    version = '1.0.0'
    can_write = True

    def __init__(self):
        self._roster = GYU_FILES

    def validate_config(self, config):
        if not isinstance(config,Mapping) or set(config)!={'app_id','member'}:
            raise GameAssetError('config','Choose an exact clear indexed GYU carrier.')
        app, member = config['app_id'], config['member']
        if type(app) is not str or type(member) is not str or member not in self._roster.get(app,{}):
            raise GameAssetError('ownership','This exact GYU carrier is outside the clear image whitelist.')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not HEADER.size<len(raw)<=MAX_CARRIER:
            raise GameAssetError('size','Native GYU carrier length differs.')
        if HEADER.unpack_from(raw)[3]!=0xffffffff:
            raise GameAssetError('variant','The source GYU is outside the clear image format.')
        scope = self._roster[config['app_id']][config['member']]
        state = read_clear_image(raw)
        if layout_digest(raw,state)!=scope['layout_sha256']:
            raise GameAssetError('ownership','The GYU immutable native regions differ from the approved source.')
        png = encode_rgba_png(state.width,state.height,state.rgba)
        return ImageDocument(self.codec_id,raw,(ImageFrame(FRAME,png,state.width,state.height),),state)

    def encode(self, document, replacements, config):
        if not isinstance(document,ImageDocument) or not isinstance(replacements,Mapping) or set(replacements)-{FRAME}:
            raise GameAssetError('contract','Expected one clear GYU frame and its immutable snapshot.')
        self.validate_config(config)
        scope = self._roster[config['app_id']][config['member']]
        if len(document.raw)!=scope['size'] or sha256(document.raw).hexdigest()!=scope['sha256']:
            raise GameAssetError('ownership','The GYU write requires the exact whitelisted stock source.')
        original = self.decode(document.raw,config)
        if original!=document or original.state!=document.state:
            raise GameAssetError('snapshot','The native GYU snapshot has changed.')
        if not replacements:
            return original.raw
        width,height,rgba = decode_png_rgba(replacements[FRAME])
        if (width,height)!=(original.state.width,original.state.height):
            raise GameAssetError('geometry','Preserve the original GYU dimensions.')
        output = write_clear_image(original.raw,original.state,rgba)
        reopened = read_clear_image(output)
        if reopened.rgba!=rgba or not byte_layout(original.state,reopened):
            raise GameAssetError('verify','Native GYU output did not reopen with the approved pixels and unchanged layout.')
        return output
