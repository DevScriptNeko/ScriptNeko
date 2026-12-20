# SPDX-License-Identifier: GPL-3.0-only
"""Embedded Tyrano icon families. Keep original alpha, masks and PNG metadata."""
from collections.abc import Mapping
from plugins.vn_nknoevl_extra import macos_icns as icns
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


ICO_HEADER = bytes.fromhex(
    '00000100010080800000010020002808010016000000280000008000000000010000'
    '01002000000000000000010000000000000000000000000000000000')
FAMILY = 'resource_homicipher_en:icons'
CHECK = icns.require


def shape(width):
    return width, width, 4, (b'sRGB', b'eXIf')


def ico_pixels(raw):
    CHECK(type(raw) is bytes and len(raw) == 67646 and raw.startswith(ICO_HEADER),
          'image', 'Expected the original 128-pixel BGRA icon format')
    bitmap = raw[62:62+65536]
    pixels = bytearray(b''.join(bitmap[i:i+512] for i in range(65024,-1,-512)))
    pixels[0::4], pixels[2::4] = pixels[2::4], pixels[0::4]
    return bytes(pixels)


class Icons:
    api_version = 1
    version = '1.0.0'
    codec_id = FAMILY
    can_write = True

    def validate_config(self, value):
        CHECK(isinstance(value, Mapping) and tuple(value) == ('format',)
              and value['format'] in ('ico', 'icns'), 'config', 'Choose the embedded Homicipher icon family')

    def decode(self, raw, config):
        self.validate_config(config)
        if config['format'] == 'ico':
            png = encode_rgba_png(128, 128, ico_pixels(raw))
            return ImageDocument(FAMILY, raw, (ImageFrame('ico', png, 128, 128),))
        frames = []
        for kind, body in icns.family(raw).items():
            if kind in icns.PNG:
                w = icns.PNG[kind]
                pixels = icns.png_pixels(body, shape(w))
            elif kind in icns.LEGACY:
                w = icns.LEGACY[kind]
                pixels = icns.argb_pixels(body, w)
            else:
                continue
            frames.append(ImageFrame(kind.decode('ascii'), encode_rgba_png(w, w, pixels), w, w))
        return ImageDocument(FAMILY, raw, tuple(frames))

    def encode(self, document, replacements, config):
        CHECK(type(document) is ImageDocument and document.codec_id == FAMILY and
              isinstance(replacements, Mapping), 'image', 'Expected an immutable embedded icon snapshot')
        original = self.decode(document.raw, config)
        CHECK(document.frames == original.frames and replacements.keys() <= {f.frame_id for f in original.frames},
              'snapshot', 'Icon source or frame selection changed')
        raw = document.raw
        entries = icns.family(raw) if config['format'] == 'icns' else None
        for frame in original.frames:
            if frame.frame_id not in replacements:
                continue
            w, h, pixels = decode_png_rgba(replacements[frame.frame_id])
            before = decode_png_rgba(frame.png)[2]
            CHECK((w,h) == (frame.width,frame.height) and pixels[3::4] == before[3::4],
                  'alpha', 'Keep native icon dimensions and alpha')
            if pixels == before:
                continue
            if entries is None:
                bmp = bytearray(pixels)
                bmp[0::4], bmp[2::4] = bmp[2::4], bmp[0::4]
                raw = raw[:62] + b''.join(bmp[i:i+512] for i in range(65024,-1,-512)) + raw[-2048:]
                CHECK(ico_pixels(raw)==pixels, 'image', 'ICO pixel verification failed')
            else:
                kind = frame.frame_id.encode('ascii')
                if kind in icns.LEGACY:
                    entries[kind] = icns.replace_argb(entries[kind], w, pixels)
                else:
                    entries[kind] = icns.png_replace(entries[kind], shape(w), before, pixels)
                    if kind in icns.PAIRS:
                        entries[icns.PAIRS[kind]] = entries[kind]
        if entries is not None:
            data = b''.join(icns.HEADER.pack(k,8+len(v))+v for k,v in entries.items())
            raw = icns.HEADER.pack(b'icns',len(data)+8)+data
        output = self.decode(raw, config)
        for frame in output.frames:
            if frame.frame_id in replacements:
                CHECK(decode_png_rgba(frame.png)==decode_png_rgba(replacements[frame.frame_id]),
                      'image', 'Icon verification failed')
        return raw
