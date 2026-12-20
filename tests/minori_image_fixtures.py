"""Own PNG samples and ancillary chunks; no game payloads or image assets."""
from io import BytesIO
import struct
import zlib

from PIL import Image

SIGNATURE = b'\x89PNG\r\n\x1a\n'
TRAILER = b'generated native PNG trailer\0\xff'


def chunk(kind, payload):
    return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind + payload) & 0xFFFFFFFF)


def chunks(raw):
    at = 8
    result = []
    while at + 12 <= len(raw):
        count, kind = struct.unpack_from('>I4s', raw, at)
        end = at + 12 + count
        assert end <= len(raw)
        payload = raw[at + 8:end - 4]
        assert zlib.crc32(kind + payload) & 0xFFFFFFFF == struct.unpack_from('>I', raw, end - 4)[0]
        result.append((kind, payload, raw[at:end]))
        at = end
        if kind == b'IEND':
            return tuple(result), raw[at:]
    raise AssertionError('Generated PNG has no IEND')


def png(mode='RGBA', width=6, height=4, *, color=None, metadata=True):
    if color is None:
        color = {'L': 73, 'RGB': (19, 57, 113), 'RGBA': (19, 57, 113, 97), 'P': 3, 'LA': (73, 97)}[mode]
    output = BytesIO()
    with Image.new(mode, (width, height), color) as image:
        image.save(output, format='PNG')
    raw = output.getvalue()
    if not metadata:
        return raw
    before = (chunk(b'gAMA', struct.pack('>I', 45455))
              + chunk(b'pHYs', struct.pack('>IIB', 2835, 2835, 1))
              + chunk(b'tEXt', b'Author\0Generated Minori fixture')
              + chunk(b'vpAg', b'unknown safe before')
              + chunk(b'vpAG', b'unknown unsafe before'))
    after = chunk(b'tEXt', b'Comment\0Generated trailing text') + chunk(b'vpBg', b'unknown safe after')
    return raw[:33] + before + raw[33:-12] + after + raw[-12:] + TRAILER
