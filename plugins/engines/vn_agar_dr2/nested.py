# SPDX-License-Identifier: GPL-3.0-only
"""Second-level TGA slots in pinned DR2 PAKs, with sparse native indices."""
import struct
from collections.abc import Mapping
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame
from plugins.vn_agar import pak_frames as pf, dr2_tga as tg
from . import special

CONFIG = {'variant':'dr2-nested-tga-v1'}
TGA = tg.Danganronpa2Tga()


def require(ok):
    if not ok:
        raise GameAssetError('layout','Unexpected DR2 nested PAK layout or frame selection')


def table(raw):
    if len(raw)<8:
        return
    n = int.from_bytes(raw[:4],'little')
    if not 0<n<=min((len(raw)-4)//4,32768):
        return
    offsets = struct.unpack_from('<%dI'%n,raw,4)
    if not 4+4*n<=offsets[0]<=len(raw):
        return
    active = [(i,v) for i,v in enumerate(offsets) if v]
    if any(v>w for (_,v),(_,w) in zip(active,active[1:])) or active[-1][1]>len(raw):
        return
    for (j,a),(_,b) in zip(active,active[1:]+[(n,len(raw))]):
        if a<b:
            yield j,a,b


def slots(raw):
    require(type(raw) is bytes and 8<=len(raw)<=16*1024**2)
    result = {}
    pixels = 0
    for i,a,b in table(raw):
        for j,c,e in table(raw[a:b]):
            v = raw[a+c:a+e]
            if len(v)<18 or v[:3] not in (b'\0\1\1',b'\0\0\2',b'\0\1\x09',b'\0\0\x0a') or v[16] not in (8,16,24,32):
                continue
            w,h = struct.unpack_from('<HH',v,12)
            pixels += w*h
            require(0<w*h and pixels<=9_000_000 and len(result)<512)
            rare = special.matches(v)
            if not rare:
                tg.layout(pf.split_alignment(v)[0])
            result[f'slot-{i:05d}-{j:05d}'] = (a+c,a+e,w,h,rare)
    require(result)
    return result


class DeepImages:
    api_version = 1
    version = '1.0.0'
    codec_id = 'vn_agar_dr2:nested'
    can_write = True
    parallel_decode = True

    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG)

    def decode(self,raw,config):
        self.validate_config(config)
        frames = []
        for key,(a,b,w,h,rare) in slots(raw).items():
            v = raw[a:b]
            png = special.decode(v) if rare else TGA.decode(pf.split_alignment(v)[0],tg.CONFIG).frames[0].png
            frames.append(ImageFrame(key,png,w,h))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self,doc,replacements,config):
        self.validate_config(config)
        require(type(doc) is ImageDocument and doc.codec_id==self.codec_id and isinstance(replacements,Mapping))
        index = slots(doc.raw)
        require(list(index)==[f.frame_id for f in doc.frames] and replacements.keys()<=index.keys())
        out = bytearray(doc.raw)
        for key,png in replacements.items():
            a,b,w,h,rare = index[key]
            v = doc.raw[a:b]
            if rare:
                data = special.encode(v,png)
            else:
                buf,pad = pf.split_alignment(v)
                native = TGA.decode(buf,tg.CONFIG)
                data = TGA.encode(native,{native.frames[0].frame_id:png},tg.CONFIG)+pad
            require(len(data)==b-a)
            out[a:b] = data
        out = bytes(out)
        require(slots(out)==index)
        return out
