"""Owned v20 streamed color round trips. SPDX-License-Identifier: GPL-3.0-only."""
from io import BytesIO
from struct import pack, pack_into
import unittest
import lzma

from plugins.vn_unity_container.seabed_2019_texture import (
    SeaBed2019Layout, SeaBed2019RgbaImage, SeaBed2019Physical, SeaBed2019Bundle, UNITY)
from plugins.vn_unity_container.texture_package import VARIANT
from scriptneko.sdk import NativePackageContext, decode_png_rgba, encode_rgba_png
from tests.test_rewrite_unity_serialized import texture, fixture, text
from tests.test_rewrite_unityfs import fixture as bundle


class SeaBed2019TextureTests(unittest.TestCase):
    def test_full_native_bundle_noop_and_fresh_arbitrary_pixels(self):
        image, codec = SeaBed2019RgbaImage(), SeaBed2019Bundle()
        pixels = pack('<HHI', 0xf800, 0x07e0, 0)
        inline = texture(native_format=10, width=4, height=4, pixels=pixels, unity_version=UNITY)
        asset, _, _ = fixture([(1, 28, inline), (2, 49, b'opaque')], version=20, unity_version=UNITY)
        virtual = b'OwnGap'+asset+b'OwnPad'
        compressed = lzma.compress(virtual, format=lzma.FORMAT_ALONE)
        packed = compressed[:5]+compressed[13:]
        raw = bundle([('CAB-owned', asset)], format_version=6, engine=UNITY, metadata_method=3,
                     block_method=1, block_override=packed, chunk_size=len(virtual))
        cfg, imagecfg = {'variant': codec.variant}, {'variant': image.variant, 'unity_version': UNITY}
        index = codec.inspect(BytesIO(raw), cfg)
        member, = index.members
        projected = BytesIO()
        codec.read_member(BytesIO(raw), index, member.key, projected, cfg)
        doc = image.decode(projected.getvalue(), imagecfg)
        wanted = bytes([31, 119, 243, 73])*16
        changed = image.encode(doc, {doc.frames[0].frame_id: encode_rgba_png(4,4,wanted)}, imagecfg)
        for replacements in ({}, {member.key: BytesIO(changed)}):
            output = BytesIO()
            codec.rebuild(BytesIO(raw), index, replacements, output, cfg)
            if not replacements:
                self.assertEqual(output.getvalue(), raw)
                continue
            fresh = codec.inspect(BytesIO(output.getvalue()), cfg)
            projected = BytesIO()
            codec.read_member(BytesIO(output.getvalue()), fresh, member.key, projected, cfg)
            self.assertEqual(decode_png_rgba(image.decode(projected.getvalue(),imagecfg).frames[0].png)[2], wanted)

    def test_streamed_native_families_edit_and_preserve_opaque_body(self):
        context = NativePackageContext('en', 'pl')
        imagecfg = {'variant': SeaBed2019RgbaImage.variant, 'unity_version': UNITY}
        for fmt in (3, 4, 10, 12):
            with self.subTest(fmt=fmt):
                pixels = {3: bytes(range(48)), 4: bytes(range(64)),
                          10: pack('<HHI', 0xf800, 0x07e0, 0),
                          12: bytes([255, 0])+bytes(6)+pack('<HHI', 0xf800, 0x07e0, 0)}[fmt]
                inline = texture(native_format=fmt, width=4, height=4, pixels=pixels, unity_version=UNITY)
                layout = SeaBed2019Layout.describe_texture(inline, UNITY, len(inline))
                prefix = bytearray(inline[:layout.pixel_offset])
                pack_into('<i', prefix, len(prefix)-4, 0)
                native = bytes(prefix)+pack('<II', 3, len(pixels))+text('pixels.resS')
                asset, _, start = fixture([(1, 28, native), (2, 49, b'owned opaque object')],
                                           version=20, unity_version=UNITY)
                sources = {'owned.assets': BytesIO(asset), 'pixels.resS': BytesIO(b'pre'+pixels+b'end')}
                cfg = {'variant': VARIANT, 'unity_version': UNITY,
                       'asset_file': 'owned.assets', 'resource_files': ['pixels.resS']}
                writer, image = SeaBed2019Physical(), SeaBed2019RgbaImage()
                index = writer.inspect(sources, cfg, context=context)
                member, = index.members
                output = BytesIO()
                writer.read_member(sources, index, member.key, output, cfg, context=context)
                doc = image.decode(output.getvalue(), imagecfg)
                self.assertEqual(image.encode(doc, {}, imagecfg), output.getvalue())
                frame, = doc.frames
                wanted = bytes([31, 119, 243, 255 if fmt == 3 else 73])*16
                changed = image.encode(doc, {frame.frame_id: encode_rgba_png(4, 4, wanted)}, imagecfg)
                for replacements in ({}, {member.key: BytesIO(changed)}):
                    outputs = {name: BytesIO() for name in sources}
                    writer.rebuild(sources, index, replacements, outputs, cfg, context=context)
                    if not replacements:
                        self.assertTrue(all(outputs[name].getvalue() == source.getvalue() for name,source in sources.items()))
                        continue
                    self.assertTrue(outputs['pixels.resS'].getvalue().startswith(sources['pixels.resS'].getvalue()))
                    self.assertEqual(outputs['owned.assets'].getvalue()[start:len(asset)], asset[start:])
                    fresh = writer.inspect(outputs, cfg, context=context)
                    view = BytesIO()
                    writer.read_member(outputs, fresh, member.key, view, cfg, context=context)
                    self.assertEqual(decode_png_rgba(image.decode(view.getvalue(), imagecfg).frames[0].png)[2], wanted)
