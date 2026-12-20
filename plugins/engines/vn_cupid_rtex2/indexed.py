# SPDX-License-Identifier: GPL-3.0-only
"""Indexed, aligned RTEX pairs. Stored byte channels are exposed without a colour-space conversion."""
from collections.abc import Mapping
from hashlib import sha256
import struct
from PIL import Image
from scriptneko.sdk import ArchiveIndex, ArchiveMember, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .common import check, OWNER, pack, rz
from .index_map import LAYOUTS
from .plugin import Pair, Texture, size
from .tiled import pixels

MODES = {'mono': (40, 1), 'rgb': (20, 3), 'plain': (20, 3), 'flagged': (4194306, 4)}


def geometry(header, length, mode):
    check(len(header) >= 32 and header[:8] == b'RTEX' + bytes(4))
    tag, count = MODES[mode]
    w, h, x, y, depth, n, typ, stride = struct.unpack_from('<4H4I', header, 8)
    check(0 < w <= x <= 4096 and 0 < h <= y <= 4096 and x*y <= 16000000)
    check(typ == tag and depth == 32 and stride == count*x and n+32 == length <= 64*1024**2)
    if mode == 'plain':
        check(n == stride*y)
    else:
        check(header[32:34] == b'RZ' and int.from_bytes(header[34:38], 'big') == stride*y)
    return x, y, count


class Channels:
    codec_id = OWNER + ':channels'
    api_version = 1
    version = '1.0.0'
    can_write = True

    def validate_config(self, c):
        check(isinstance(c, Mapping) and set(c) == {'mode'} and type(c['mode']) is str and c['mode'] in MODES)

    def decode(self, raw, c):
        self.validate_config(c)
        check(type(raw) is bytes)
        mode = c['mode']
        w, h, count = geometry(raw[:38], len(raw), mode)
        channels = raw[32:] if mode == 'plain' else rz(raw[32:])
        check(len(channels) == w*h*count)
        im = Image.frombytes({1: 'L', 3: 'RGB', 4: 'RGBA'}[count], (w, h), channels)
        frame = ImageFrame('canvas', encode_rgba_png(w, h, im.convert('RGBA').tobytes()), w, h)
        return ImageDocument(self.codec_id, raw, (frame,), sha256(raw).digest())

    def encode(self, doc, replacements, c):
        check(type(doc) is ImageDocument and isinstance(replacements, Mapping) and set(replacements) <= {'canvas'})
        expected = self.decode(doc.raw, c)
        check(doc == expected and doc.state == expected.state)
        if not replacements:
            return doc.raw
        w, h, rgba = decode_png_rgba(replacements['canvas'])
        check((w, h) == (doc.frames[0].width, doc.frames[0].height))
        if rgba == decode_png_rgba(doc.frames[0].png)[2]:
            return doc.raw
        mode = c['mode']
        if mode == 'flagged':
            body = rgba
        else:
            check(rgba[3::4] == b'\xff'*(w*h))
            if mode == 'mono':
                check(rgba[0::4] == rgba[1::4] == rgba[2::4])
                body = rgba[0::4]
            else:
                body = Image.frombytes('RGBA', (w, h), rgba).convert('RGB').tobytes()
        data = body if mode == 'plain' else pack(body)
        result = doc.raw[:20] + struct.pack('<I', len(data)) + doc.raw[24:32] + data
        check(decode_png_rgba(self.decode(result, c).frames[0].png)[2] == rgba)
        return result


class IndexedPair(Pair):
    codec_id = OWNER + ':indexed'

    def validate_config(self, c):
        check(isinstance(c, Mapping) and set(c) == {'bank'} and type(c['bank']) is str and c['bank'] in LAYOUTS)

    def snapshot(self, sources, c, context):
        self.validate_context(c, context=context)
        bank = c['bank']
        signature, header_hash, aligned, fields = LAYOUTS[bank]
        check(set(sources) == {bank+'.memfs', bank+'.membody'})
        meta, body = sources[bank+'.memfs'], sources[bank+'.membody']
        check(21 < size(meta) <= 2**20 and 0 < size(body) <= 2**31)
        meta.seek(0)
        data = meta.read(size(meta))
        masked = bytearray(data)
        rows, modes, members = {}, {}, []
        digest = sha256()
        for i, (at, fmt, mode) in enumerate(fields):
            check(at + struct.calcsize(fmt) <= len(data))
            pos, n = struct.unpack_from(fmt, data, at)
            struct.pack_into(fmt, masked, at, 0, 0)
            check(0 < n <= 64*1024**2 and pos+n <= size(body))
            rows[i] = pos, n, at, fmt
            if mode == 'skip':
                continue
            modes[i] = mode
            body.seek(pos)
            header = body.read(min(n, 38))
            if mode in MODES:
                geometry(header, n, mode)
            else:
                check(len(header) == 38 and header[:4] == b'RTEX' and header[32:34] == b'RZ')
                w, h, x, y, depth, packed, tag, stride = struct.unpack_from('<4H4I', header, 8)
                check(depth == 32 and tag == 2 and packed+32 == n and stride == 4*x)
                check(int.from_bytes(header[34:38], 'big') == stride*y)
            digest.update(header[:20]+header[24:32])
            members.append(ArchiveMember(f'p{i}', f'{i:05d}.{mode}', n))
        check(sha256(masked).hexdigest() == signature and digest.hexdigest() == header_hash)
        prev = 0
        for pos, n, _, _ in sorted(rows.values()):
            check(pos == ((prev+3)//4*4 if aligned else prev))
            if pos > prev:
                body.seek(prev)
                check(body.read(pos-prev) == bytes(pos-prev))
            prev = pos+n
        check(prev == size(body))
        return ArchiveIndex(self.codec_id, tuple(members), sha256(data).digest()), rows, modes, data, body

    def padding(self, bank, pos):
        return -pos % 4 if LAYOUTS[bank][2] else 0

    def verify_change(self, i, modes, raw):
        mode = modes[i]
        if mode == 'large':
            pixels(raw)
        elif mode == 'rgba':
            Texture().decode(raw, {})
        else:
            Channels().decode(raw, {'mode': mode})
