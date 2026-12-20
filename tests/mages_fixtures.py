"""Generated MAGES wire fixtures and independent inspection helpers.

No proprietary script, story, image or font payload is present here.
"""
from io import BytesIO
import struct

from PIL import Image, PngImagePlugin

ASCII = '　0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz /:-;!?\'.@#%~*&`()ﾟ^>+<ﾉ･="$′‚[\\]_{|}'


def glyphs(text):
    return b''.join((0x8000 + ASCII.index(char)).to_bytes(2, 'big') for char in text)


def mes(records=None, *, padding=b''):
    if records is None:
        records = [(100, glyphs('Hello!') + b'\x03\xff'), (500, None),
                   (900, b'\x01' + glyphs('Aria') + b'\x02' + glyphs('Stay?') + b'\xff')]
    table, body = bytearray(), bytearray(padding)
    for ident, raw in records:
        table.extend(struct.pack('<II', ident, len(body) if raw is not None else 0xffffffff))
        if raw is not None:
            body.extend(raw)
    return b'MES\0' + struct.pack('<III', 1, len(records), 16 + len(table)) + table + body + b'TRAILER'


def mes_directory(raw):
    count, base = struct.unpack_from('<II', raw, 8)
    return base, tuple(struct.unpack_from('<II', raw, 16 + i * 8) for i in range(count))


def mpk(entries=None):
    entries = entries or [(17, 'story.msb', mes()), (51, 'keep.bin', b'opaque\0native')]
    header = bytearray(64)
    header[:8] = b'MPK\0\0\0\x02\0'
    struct.pack_into('<Q', header, 8, len(entries))
    header[16:] = b'H' * 48
    directory, body = bytearray(), bytearray(b'GAP')
    base = 64 + 256 * len(entries)
    for ident, name, raw in entries:
        record = bytearray(256)
        struct.pack_into('<IIQQQ', record, 0, 0, ident, base + len(body), len(raw), len(raw))
        name = name.encode('utf-8')
        record[32:32 + len(name)] = name
        record[32 + len(name) + 1:] = bytes([ident & 255]) * (223 - len(name))
        directory.extend(record)
        body.extend(raw + b'PAD')
    return bytes(header + directory + body + b'TAIL')


def mpk_members(raw):
    count = struct.unpack_from('<Q', raw, 8)[0]
    rows = []
    for i in range(count):
        at = 64 + i * 256
        flags, ident, offset, size, unpacked = struct.unpack_from('<IIQQQ', raw, at)
        name = raw[at + 32:at + 256].split(b'\0', 1)[0].decode('utf-8')
        rows.append((ident, name, offset, size, raw[offset:offset + size]))
    return rows


def raster(fmt='PNG', mode='RGBA', size=(5, 4), color=None):
    color = color if color is not None else {'RGBA': (20, 40, 60, 128), 'L': 90, 'LA': (80, 90)}[mode]
    output = BytesIO()
    with Image.new(mode, size, color) as image:
        if fmt == 'PNG':
            info = PngImagePlugin.PngInfo()
            info.add_text('Comment', 'Generated native metadata')
            image.save(output, format=fmt, pnginfo=info, dpi=(72, 72))
        else:
            image.save(output, format=fmt, lossless=True, exact=True)
    return output.getvalue()
