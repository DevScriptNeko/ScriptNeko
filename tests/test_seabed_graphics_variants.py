"""Owned exact-edition native batch round trips, never game files."""
from io import BytesIO
from struct import pack
import unittest

from plugins.vn_unity_container.seabed_2019_texture import (
    SeaBed2019Bundle, SeaBed2019RgbaImage, SeaBed2019PatchBundle, SeaBed2019PatchImage)
from plugins.vn_unity_container.seabed_recent_texture import (
    SeaBed2021Bundle, SeaBed2021Image, SeaBed2022Bundle, SeaBed2022Image)
from plugins.vn_unity_container.seabed_images import (
    SeaBed2019PublicImage, SeaBed2019PatchPublicImage, SeaBed2021PublicImage, SeaBed2022PublicImage)
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from tests.test_rewrite_unity_serialized import texture, fixture
from tests.test_rewrite_unityfs import fixture as bundle


class SeaBedExactVariants(unittest.TestCase):
    def test_every_observed_edition_preserves_native_views_and_mask_semantics(self):
        variants = ((SeaBed2019Bundle, SeaBed2019RgbaImage, 20),
                    (SeaBed2019PatchBundle, SeaBed2019PatchImage, 20),
                    (SeaBed2021Bundle, SeaBed2021Image, 22),
                    (SeaBed2022Bundle, SeaBed2022Image, 22),
                    (SeaBed2019Bundle, SeaBed2019PublicImage, 20),
                    (SeaBed2019PatchBundle, SeaBed2019PatchPublicImage, 20),
                    (SeaBed2021Bundle, SeaBed2021PublicImage, 22),
                    (SeaBed2022Bundle, SeaBed2022PublicImage, 22))
        for bundle_type, image_type, version in variants:
            codec, image = bundle_type(), image_type()
            unity = image.unity_version
            families = (3,4,10,12) if version == 20 else (1,3,4,10,12)
            with self.subTest(unity=unity):
                objects = []
                for i, fmt in enumerate(families):
                    pixels = {1: bytes(range(16)), 3: bytes(range(48)), 4: bytes(range(64)),
                              10: pack('<HHI', 0xf800, 0x07e0, 0),
                              12: bytes([255,0])+bytes(6)+pack('<HHI', 0xf800, 0x07e0, 0)}[fmt]
                    raw = texture(native_format=fmt, width=4, height=4, pixels=pixels, unity_version=unity)
                    objects.append((i+1, 28, raw))
                objects.append((99, 49, b'owned opaque'))
                asset, _, _ = fixture(objects, version=version, unity_version=unity)
                raw = bundle([('CAB-owned',asset)], format_version=8 if version==22 else 6,
                             engine=unity, metadata_method=3, block_method=3)
                cfg = {'variant':codec.variant}
                imagecfg = {'variant':image.variant,'unity_version':unity}
                index = codec.inspect(BytesIO(raw),cfg)
                self.assertEqual(len(index.members),len(families))
                replacements, wanted = {}, {}
                for member, fmt in zip(index.members,families,strict=True):
                    stream = BytesIO()
                    codec.read_member(BytesIO(raw),index,member.key,stream,cfg)
                    doc = image.decode(stream.getvalue(),imagecfg)
                    self.assertEqual(image.encode(doc,{},imagecfg),stream.getvalue())
                    rgba = (bytes([255,255,255,73]) if fmt==1 else bytes([31,119,243,255 if fmt==3 else 73]))*16
                    frame, = doc.frames
                    replacements[member.key] = BytesIO(image.encode(doc,{frame.frame_id:encode_rgba_png(4,4,rgba)},imagecfg))
                    wanted[member.key] = rgba
                for edits in ({},replacements):
                    output = BytesIO()
                    codec.rebuild(BytesIO(raw),index,edits,output,cfg)
                    if not edits:
                        self.assertEqual(output.getvalue(),raw)
                        continue
                    fresh = codec.inspect(BytesIO(output.getvalue()),cfg)
                    for member in fresh.members:
                        stream = BytesIO()
                        codec.read_member(BytesIO(output.getvalue()),fresh,member.key,stream,cfg)
                        doc = image.decode(stream.getvalue(),imagecfg)
                        self.assertEqual(decode_png_rgba(doc.frames[0].png)[2],wanted[member.key])
                with self.assertRaises(GameAssetError):
                    image.validate_config(dict(imagecfg,unity_version='2022.3.17f1'))
