"""Synthetic regressions for coordinated Softpal dialogue and PAC export."""
from io import BytesIO
from importlib.util import find_spec
import struct
import unittest

from plugins.vn_softpal.archive import SoftpalPac, VARIANT as PAC_VARIANT
from plugins.vn_softpal.graphics import (SoftpalGraphics, VARIANT as GRAPHICS_VARIANT,
    build_overlay, deflate, filter_write, ge_plane, pack_pgd, pgd_plane, Plane, unpack_pgd)
from plugins.vn_softpal.graphics_mode2 import SoftpalGeMode2, VARIANT as MODE2_VARIANT
from plugins.vn_softpal.scenario import SoftpalDialogue, VARIANT, pack_parts, unpack_parts
from plugins.vn_softpal.tga import FOOTER, HEADER, SoftpalTga, VARIANT as TGA_VARIANT
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png

FORMAT = {'variant': VARIANT}
PAC = {'variant': PAC_VARIANT, 'scenario': True}


def scenario(message='Original line', actor='Owned speaker'):
    table = b'_TEXT_LIST__' + struct.pack('<II', 2, 0) + message.encode('utf-8') + b'\0'
    actor_offset = len(table)
    table += struct.pack('<I', 1) + actor.encode('cp932') + b'\0'
    code = b'Sv20' + b'\0' * 8 + struct.pack('<9I',
        0x1001F, 16, 0x1001F, actor_offset, 0x1001F, 7, 0x10017, 0x20002, 0)
    return code, table, b'_POINT_LIST_****' + struct.pack('<I', 0)


def pac(entries):
    header = struct.pack('<4sII', b'PAC ', 31, len(entries)) + b'\x8e' * 2040
    data = b''.join(entries.values())
    table = bytearray()
    offset = len(header) + len(entries) * 40
    for name, payload in entries.items():
        table.extend(struct.pack('<32sII', name, len(payload), offset))
        offset += len(payload)
    body = header + table + data
    return body + struct.pack('<I4s', sum(body) & 0xFFFFFFFF, b'EOF ')


class SoftpalTests(unittest.TestCase):
    def test_literal_projection_retains_native_name_and_canonical_points(self):
        original = scenario('<s40>Original</s>', '架空')
        f = SoftpalDialogue()
        doc = f.parse(pack_parts(original), FORMAT)
        self.assertEqual([(u.source, u.speaker) for u in doc.units], [('<s40>Original</s>', '架空')])
        unit, = doc.units
        self.assertEqual(f.render(doc, {}, FORMAT), doc.raw)
        with self.assertRaises(FormatError):
            f.render(doc, {unit.key: 'Unsafe control replacement'}, FORMAT)
        result = f.render(doc, {unit.key: '<s40>Zmieniony</s>'}, FORMAT)
        self.assertEqual(f.parse(result, FORMAT).units[0].speaker, unit.speaker)
        self.assertEqual(f.parse(result, FORMAT).units[0].source, '<s40>Zmieniony</s>')
        code, table, points = unpack_parts(result)
        self.assertEqual(points, original[-1])
        self.assertEqual(code[:16] + code[20:], original[0][:16] + original[0][20:])
        self.assertEqual(table[16:len(original[1])], original[1][16:])

    def test_archive_footer_exact_noop_and_multimember_edit(self):
        parts = scenario()
        original = pac(dict(zip((b'SCRIPT.SRC', b'TEXT.DAT', b'POINT.DAT', b'~PACINFO~'), (*parts, b'keep'))))
        codec, source = SoftpalPac(), BytesIO(original)
        index = codec.inspect(source, PAC)
        output = BytesIO()
        codec.rebuild(source, index, {}, output, PAC)
        self.assertEqual(output.getvalue(), original)
        virtual = BytesIO()
        codec.read_member(source, index, 'script-table', virtual, PAC)
        self.assertEqual(unpack_parts(virtual.getvalue()), parts)
        f = SoftpalDialogue()
        doc = f.parse(virtual.getvalue(), FORMAT)
        edited = f.render(doc, {doc.units[0].key: 'Owned revised line'}, FORMAT)
        output = BytesIO()
        codec.rebuild(source, index, {'script-table': BytesIO(edited)}, output, PAC)
        rebuilt = codec.inspect(output, PAC)
        sibling = BytesIO()
        codec.read_member(output, rebuilt, '3', sibling, PAC)
        self.assertEqual(sibling.getvalue(), b'keep')
        self.assertEqual(rebuilt.state.header, index.state.header)
        corrupted = original[:-8] + bytes((original[-8] ^ 1,)) + original[-7:]
        with self.assertRaisesRegex(GameAssetError, 'footer'):
            codec.inspect(BytesIO(corrupted), PAC)
        with self.assertRaisesRegex(GameAssetError, 'point table'):
            codec.rebuild(source, index, {'script-table': BytesIO(pack_parts((*parts[:2], parts[2]+b'\0'*4)))}, BytesIO(), PAC)

    def test_pgd_edit_retains_exact_dependency_and_shared_base_is_immutable(self):
        native = bytes((10, 20, 30, 255)) * 4
        geo = b'GE \0' + struct.pack('<iiIIIIHH', 0, 0, 2, 2, 2, 2, 3, 0)
        ge = geo + deflate(struct.pack('<4H', 0x4000, 32, 2, 2) + filter_write(native, 2, 2, 4))
        pheader = b'PGD3' + struct.pack('<5H', 0, 0, 1, 1, 32) + b'BASE.PGD'.ljust(34, b'\0')
        source_plane = ge_plane(ge)
        pgd = build_overlay(pheader + b'\0' * 8, source_plane, Plane(1, 1, 4, bytes((1, 2, 3, 255))))
        archive = SoftpalPac()
        config = dict(PAC, scenario=False, graphics=True)
        original = BytesIO(pac({b'BASE.PGD': ge, b'OVERLAY.PGD': pgd, b'KEEP': b'original'}))
        index = archive.inspect(original, config)
        graphics = SoftpalGraphics()
        cfg = {'variant': GRAPHICS_VARIANT}
        base_image = graphics.decode(ge, cfg)
        overlay_image = graphics.decode(pack_pgd(pgd, ge), cfg)
        base = graphics.encode(base_image, {'image': encode_rgba_png(2, 2, bytes((70, 60, 50, 255))*4)}, cfg)
        changed = graphics.encode(overlay_image, {'image': encode_rgba_png(1, 1, bytes((8, 7, 6, 255)))}, cfg)
        self.assertTrue(index.member('0').name.startswith('native/'))
        with self.assertRaisesRegex(GameAssetError, 'Shared'):
            archive.rebuild(original, index, {'0': BytesIO(base), '1': BytesIO(changed)}, BytesIO(), config)
        output = BytesIO()
        archive.rebuild(original, index, {'1': BytesIO(changed)}, output, config)
        fresh = archive.inspect(output, config)
        encoded_crop = BytesIO()
        archive.read_member(output, fresh, '1', encoded_crop, config)
        raw_overlay, raw_base = unpack_pgd(encoded_crop.getvalue())
        self.assertEqual(raw_base, ge)
        self.assertEqual(pgd_plane(raw_overlay, ge_plane(raw_base)).pixels, bytes((6, 7, 8, 255)))
        alien = pack_pgd(unpack_pgd(changed)[0], base)
        with self.assertRaisesRegex(GameAssetError, 'dependency'):
            archive.rebuild(original, index, {'1': BytesIO(alien)}, BytesIO(), config)

    def test_tga_bottom_up_grayscale_is_exact_and_rejects_color(self):
        cfg = {'variant': TGA_VARIANT}
        raw = HEADER.pack(0, 0, 3, 0, 0, 0, 0, 0, 1, 2, 8, 8) + bytes((4, 8)) + FOOTER
        codec = SoftpalTga()
        image = codec.decode(raw, cfg)
        self.assertEqual(decode_png_rgba(image.frames[0].png)[2], bytes((8, 8, 8, 255, 4, 4, 4, 255)))
        self.assertEqual(codec.encode(image, {'image': image.frames[0].png}, cfg), raw)
        with self.assertRaisesRegex(GameAssetError, 'grayscale'):
            codec.encode(image, {'image': encode_rgba_png(1, 2, bytes((255, 0, 0, 255))*2)}, cfg)

    @unittest.skipUnless(find_spec('numpy'), 'GE mode 2 requires the optional game-assets dependency')
    def test_mode2_preserves_chroma_and_checks_exact_representability(self):
        cfg = {'variant': MODE2_VARIANT}
        head = b'GE \0' + struct.pack('<iiIIIIHH', 0, 0, 2, 2, 2, 2, 2, 0)
        raw = head + deflate(bytes((0, 0, 12, 24, 48, 96)))
        codec = SoftpalGeMode2()
        document = codec.decode(raw, cfg)
        pixels = bytes((13, 13, 13, 255, 24, 24, 24, 255, 48, 48, 48, 255, 96, 96, 96, 255))
        updated = codec.encode(document, {'image': encode_rgba_png(2, 2, pixels)}, cfg)
        self.assertEqual(updated[:32], head)
        self.assertEqual(decode_png_rgba(codec.decode(updated, cfg).frames[0].png)[2], pixels)
        with self.assertRaisesRegex(GameAssetError, 'chroma'):
            codec.encode(document, {'image': encode_rgba_png(2, 2, bytes((100,)) + pixels[1:])}, cfg)
