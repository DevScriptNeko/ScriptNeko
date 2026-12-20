# SPDX-License-Identifier: GPL-3.0-only
"""Shared guarded localization and legacy icon codecs for the two AGAR editions."""
from collections.abc import Mapping
import re, struct
from scriptneko.sdk import Document, Unit, FormatError
from . import dr2_localization as common
TOKEN = re.compile(r'<(?:CLT|RUB)(?: [0-9]+)*>|[<>]|\\[nrt]|%[A-Z][A-Z_0-9]*%|%[di%]|[\r\n%#\[\]{}$\\@罰◇○山□]')


def need(ok):
    if not ok:
        raise FormatError('layout', 'Unqualified AGAR layout, control change or text length')


class Menu:
    api_version = 1
    version = '1.0.0'

    def validate_config(self, config):
        need(isinstance(config,Mapping) and dict(config)==self.settings)

    def parse(self,raw,config):
        self.validate_config(config)
        groups = common.sections(raw)
        units = []
        for i,text in enumerate(groups[1].values):
            if text.strip():
                need(groups[0].values.count(groups[0].values[i])==1)
                need(all(c.isprintable() for c in text))
                units.append(Unit(f'en-{i:04d}',text,order=len(units)))
        return Document(self.format_id,raw,tuple(units),groups)

    def render(self,document,translations,config):
        need(type(document) is Document and isinstance(translations,Mapping))
        base = self.parse(document.raw,config)
        need(base==document and base.state==document.state)
        need(translations.keys() <= {u.key for u in base.units})
        ids,en,ja,zh = base.state
        values = list(en.values)
        for u in base.units:
            target = translations.get(u.key,u.source)
            need(type(target) is str and target.strip() and len(target)<=common.MAX_TEXT)
            need(all(c.isprintable() for c in target) and TOKEN.findall(target)==TOKEN.findall(u.source))
            values[int(u.key[3:])] = target
        changed = struct.pack('<I',4)+ids.complete+common.build_english(en.header,values)+ja.complete+zh.complete
        need(common.sections(changed)[1].values==tuple(values))
        return changed


from plugins.vn_agar import direct_icns as icns, direct_icons as ico
from scriptneko.sdk import ImageDocument,ImageFrame,GameAssetError,encode_rgba_png,decode_png_rgba

LEGACY = {b'il32':(32,b'l8mk'),b'is32':(16,b's8mk')}


def image_check(ok):
    if not ok:
        raise GameAssetError('layout','Unexpected AGAR ICNS data or changed dimensions')


def planes(blob, count):
    pos = 0
    for _ in range(3):
        data = bytearray()
        while len(data)<count:
            image_check(pos<len(blob))
            flag = blob[pos]
            pos += 1
            if flag>=128:
                image_check(pos<len(blob))
                data.extend(blob[pos:pos+1]*(flag-125))
                pos += 1
            else:
                data.extend(blob[pos:pos+flag+1])
                pos += flag+1
        image_check(len(data)==count)
        yield data
    image_check(pos==len(blob))


def family(raw):
    image_check(type(raw) is bytes and 8<=len(raw)<=8*1024**2 and
                icns.HEADER.unpack_from(raw)==(b'icns',len(raw)))
    entries = {}
    pos = 8
    for tag in icns.ORDER:
        image_check(pos+8<=len(raw))
        key,n = icns.HEADER.unpack_from(raw,pos)
        image_check(key==tag and 8<n<=len(raw)-pos)
        entries[key] = raw[pos+8:pos+n]
        pos += n
    image_check(pos==len(raw))
    return entries


class Icons:
    api_version = 1
    version = '1.0.0'
    can_write = True

    def validate_config(self,config):
        image_check(isinstance(config,Mapping) and dict(config)==self.settings)

    def decode(self,raw,config):
        self.validate_config(config)
        data = family(raw)
        frames = []
        for tag,shape in icns.PNG_SHAPES.items():
            w,h = shape[:2]
            png = encode_rgba_png(w,h,ico.png_pixels(data[tag],shape))
            frames.append(ImageFrame(tag.decode(),png,w,h))
        for tag,(w,mask) in LEGACY.items():
            image_check(len(data[mask])==w*w)
            pixels = bytearray(4*w*w)
            for i,channel in enumerate(planes(data[tag],w*w)):
                pixels[i::4] = channel
            pixels[3::4] = data[mask]
            frames.append(ImageFrame(tag.decode(),encode_rgba_png(w,w,bytes(pixels)),w,w))
        return ImageDocument(self.codec_id,raw,tuple(frames))

    def encode(self,doc,replacements,config):
        self.validate_config(config)
        image_check(type(doc) is ImageDocument and doc.codec_id==self.codec_id and isinstance(replacements,Mapping))
        original = self.decode(doc.raw,config)
        data = family(doc.raw)
        image_check(replacements.keys() <= {x.frame_id for x in original.frames})
        for f in original.frames:
            if f.frame_id not in replacements:
                continue
            tag = f.frame_id.encode()
            w,h,pix = decode_png_rgba(replacements[f.frame_id])
            image_check((w,h)==(f.width,f.height))
            before = decode_png_rgba(f.png)[2]
            if pix==before:
                continue
            if tag in LEGACY:
                # The legacy format accepts literal runs of 1..128 bytes.
                if any(pix[i::4]!=before[i::4] for i in range(3)):
                    data[tag] = b''.join(bytes([len(chunk)-1])+chunk for c in range(3)
                        for j in range(0,w*h,128) for chunk in [pix[4*j+c:4*(j+128)+c:4]])
                data[LEGACY[tag][1]] = pix[3::4]
            else:
                data[tag] = ico.png_replace(data[tag],icns.PNG_SHAPES[tag],before,pix)
        payload = b''.join(icns.HEADER.pack(tag,len(buf)+8)+buf for tag,buf in data.items())
        return icns.HEADER.pack(b'icns',len(payload)+8)+payload


