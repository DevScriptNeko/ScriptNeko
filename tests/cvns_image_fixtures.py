"""Own inert PNG and MSK0 samples, without game/font payloads."""
from io import BytesIO
import struct
import zlib

from PIL import Image


def msk0(width=4, height=3, *, value=73, samples=None):
    samples = bytes((value,)) * (width * height) if samples is None else samples
    return struct.pack('<4sIII', b'MSK0', 16, width, height) + samples


def chunk(kind, payload):
    return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind + payload) & 0xFFFFFFFF)


def png(mode='RGBA', width=4, height=3):
    color = (17, 53, 109, 0) if mode == 'RGBA' else (17, 53, 109)
    stream = BytesIO()
    with Image.new(mode, (width, height), color) as image:
        image.save(stream, 'PNG')
    raw = stream.getvalue()
    return (raw[:33] + chunk(b'tEXt', b'Author\0Generated CVNS fixture')
            + chunk(b'vpAg', b'safe unknown') + chunk(b'vpAG', b'unsafe unknown')
            + raw[33:] + b'generated native PNG tail\0\xff')
