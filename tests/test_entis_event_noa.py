# SPDX-License-Identifier: GPL-3.0-only
from contextlib import nullcontext
from io import BytesIO
from struct import pack
from unittest import TestCase
from unittest.mock import patch

from plugins.vn_entis_plain import eri_gamma, event_noa, noa
from scriptneko.sdk import decode_png_rgba, encode_rgba_png


def eri(pixels, reference=None):
    width, height = 9, 10
    info = eri_gamma.IMAGE.pack(0x20100, 0x03020000, -1, 1, width, height, 24, 0, 0, 0, 0, 3, 0, 0, 0)
    header = noa.SECTION.pack(b'FileHdr ', 20) + pack('<5I', 0x20100, 1, 1, 1, 0)
    header += noa.SECTION.pack(b'ImageInf', len(info)) + info
    if reference:
        note = f'#reference-file\n{reference}\n'.encode()
        header += noa.SECTION.pack(b'descript', len(note)) + note
    frame = noa.SECTION.pack(b'ImageFrm', 5) + b'\1\0\0\0\0'
    body = noa.SECTION.pack(b'Header  ', len(header)) + header + noa.SECTION.pack(b'Stream  ', len(frame)) + frame
    raw = b'Entis\x1a\0\0' + bytes(48) + pack('<Q', len(body)) + body
    args = {'allow_reference': bool(reference)}
    return eri_gamma.encoded_pixels(raw, eri_gamma.envelope(raw, **args), pixels, **args)


def archive(entries):
    names = [(name.encode() + b'\0', data) for name, data in entries]
    size = 4 + sum(noa.ENTRY.size + 4 + len(name) for name, _ in names)
    position = noa.SECTION.size + size
    prefix, contents = pack('<I', len(names)), b''
    for name, data in names:
        prefix += noa.ENTRY.pack(len(data), noa.FILE, 0, position, 0, 0) + pack('<I', len(name)) + name
        contents += noa.SECTION.pack(b'filedata', len(data)) + data
        position += noa.SECTION.size + len(data)
    body = noa.SECTION.pack(b'DirEntry', len(prefix)) + prefix + contents
    return noa.HEADER.pack(b'Entis\x1a\0\0', 0x02000400, 0, b'ERISA-Archive file', len(body)) + body


class EntisEventNoaTest(TestCase):
    def test_base_and_variant_edits_preserve_projected_sibling(self):
        raw = archive((('root.eri', eri(bytes((20, 40, 60, 255)) * 90)),
                       ('one.eri', eri(bytes((10, 20, 30, 255)) * 90, 'root.eri')),
                       ('two.eri', eri(bytes((30, 50, 70, 255)) * 90, 'root.eri'))))
        codec = event_noa.EventNoa()
        image = event_noa.EventImage()
        config = event_noa.OPTIONS
        source = BytesIO(raw)
        with patch.object(event_noa, 'DIMENSIONS', {(9, 10)}):
            index = codec.inspect(source, config)
            root, one, two = (m.key for m in index.members)
            keys = (two, root, one)
            members = {key: BytesIO() for key in keys}
            received = []

            def open_output(key):
                received.append(key)
                return nullcontext(members[key])

            codec.read_members(source, index, keys, open_output, config)
            self.assertEqual(tuple(received), keys)
            no_op = BytesIO()
            codec.rebuild(source, index, {}, no_op, config)
            self.assertEqual(no_op.getvalue(), raw)
            old = image.decode(members[one].getvalue(), config)
            width, height, current = decode_png_rgba(old.frames[0].png)
            self.assertEqual(current[:4], bytes((30, 60, 90, 255)))
            new = bytes((31, 60, 90, 255)) + current[4:]
            replacement = image.encode(old, {'image': encode_rgba_png(width, height, new)}, config)
            destination = BytesIO()
            replacement_base = eri(bytes((100, 120, 140, 255)) * 90)
            codec.rebuild(source, index, {root: BytesIO(replacement_base), one: BytesIO(replacement)}, destination, config)
            fresh = codec.inspect(destination, config)
            result = {key: BytesIO() for key in keys}
            codec.read_members(destination, fresh, keys, lambda key: nullcontext(result[key]), config)
            self.assertEqual(result[one].getvalue(), replacement)
            self.assertEqual(result[two].getvalue(), members[two].getvalue())
            self.assertEqual(result[root].getvalue(), replacement_base)
            self.assertEqual(source.getvalue(), raw)
