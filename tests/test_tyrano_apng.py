# SPDX-License-Identifier: GPL-3.0-only
import unittest
from dataclasses import replace
from struct import pack, unpack
from zlib import compress
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_tyrano_electron.apng import NativeApngImage, VARIANT, SIGNATURE, chunk, parse

CFG = {"variant": VARIANT}


def fixture(poster=False, split=True):
    parts = [SIGNATURE, chunk(b"IHDR", pack(">IIBBBBB", 3, 2, 8, 6, 0, 0, 0)),
             chunk(b"acTL", pack(">II", 3, 7)), chunk(b"tEXt", b"Author\x00synthetic")]
    sequence = 0
    def pixels(w, h, value):
        return compress(b"".join(bytes([0]) + bytes(value) * w for _ in range(h)))
    if poster:
        parts.append(chunk(b"IDAT", pixels(3, 2, (10, 20, 30, 255))))
    for i, (w, h, x, y, dispose, blend) in enumerate(((3, 2, 0, 0, 0, 0), (1, 2, 2, 0, 1, 1), (2, 1, 0, 1, 2, 0))):
        parts.append(chunk(b"fcTL", pack(">IIIIIHHBB", sequence, w, h, x, y, 2+i, 0 if i == 1 else 100, dispose, blend)))
        sequence += 1
        payload = pixels(w, h, (40+i, 50, 60, 200))
        streams = (payload[:4], payload[4:]) if split else (payload,)
        for stream in streams:
            if i == 0 and not poster:
                parts.append(chunk(b"IDAT", stream))
            else:
                parts.append(chunk(b"fdAT", pack(">I", sequence) + stream))
                sequence += 1
    return b"".join(parts) + chunk(b"IEND", b"")


class NativeApngTests(unittest.TestCase):
    def test_exact_patch_edits_and_controls(self):
        codec = NativeApngImage()
        for poster in (False, True):
            raw = fixture(poster)
            doc = codec.decode(raw, CFG)
            self.assertEqual(codec.encode(doc, {}, CFG), raw)
            self.assertEqual(codec.encode(doc, {f.frame_id:f.png for f in doc.frames}, CFG), raw)
            selected = doc.frames[-1]
            w, h, rgba = decode_png_rgba(selected.png)
            rgba = bytes([99]) + rgba[1:]
            out = codec.encode(doc, {selected.frame_id:encode_rgba_png(w,h,rgba)}, CFG)
            edited = codec.decode(out, CFG)
            self.assertEqual(edited.state.rectangles, doc.state.rectangles)
            self.assertEqual(edited.state.plays, 7)
            self.assertEqual([f.png for f in edited.frames[:-1]], [f.png for f in doc.frames[:-1]])
            self.assertEqual(decode_png_rgba(edited.frames[-1].png)[2], rgba)
            self.assertIn((b"tEXt", b"Author\x00synthetic"), edited.state.chunks)
            self.assertLess(len(edited.state.chunks),len(doc.state.chunks))

    def test_refuse_bad_crc_sequence_controls_and_count(self):
        raw = fixture()
        with self.assertRaises(GameAssetError): NativeApngImage().decode(raw[:-5]+b"XXXXX", CFG)
        parsed = parse(raw)
        for kind, transform in ((b"fcTL", lambda d:pack(">I",999)+d[4:]), (b"acTL",lambda d:pack(">II",4,7)), (b"IHDR",lambda d:d[:8]+bytes([16])+d[9:])):
            chunks=list(parsed.chunks);i=next(i for i,(k,_) in enumerate(chunks) if k==kind);chunks[i]=(kind,transform(chunks[i][1]))
            bad=SIGNATURE+b"".join(chunk(k,d) for k,d in chunks)
            with self.assertRaises(GameAssetError): NativeApngImage().decode(bad,CFG)

    def test_unknown_metadata_policy(self):
        raw=fixture();at=raw.index(b"IEND")-4
        codec=NativeApngImage()
        for kind in (b"abCD",b"ABCD",b"dSIG"):
            with self.assertRaises(GameAssetError):codec.decode(raw[:at]+chunk(kind,b"opaque")+raw[at:],CFG)
        safe=raw[:at]+chunk(b"abCd",b"opaque")+raw[at:]
        doc=codec.decode(safe,CFG);f=doc.frames[-1];w,h,p=decode_png_rgba(f.png)
        out=codec.encode(doc,{f.frame_id:encode_rgba_png(w,h,bytes([0])+p[1:])},CFG)
        self.assertIn(chunk(b"abCd",b"opaque"),out)

    def test_geometry_identity_and_forged_state(self):
        codec=NativeApngImage();doc=codec.decode(fixture(),CFG)
        with self.assertRaises(GameAssetError):codec.encode(doc,{"missing":doc.frames[0].png},CFG)
        with self.assertRaises(GameAssetError):codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(1,1,bytes(4))},CFG)
        with self.assertRaises(GameAssetError):codec.encode(replace(doc,state=None),{},CFG)
        with self.assertRaises(GameAssetError):codec.encode(doc,{}, {"variant":"unknown"})

    def test_callback_cannot_mutate_snapshot(self):
        codec=NativeApngImage();doc=codec.decode(fixture(),CFG)
        class Evil(dict):
            def items(self):
                object.__setattr__(doc,"state",None)
                return super().items()
        with self.assertRaises(GameAssetError):codec.encode(doc,Evil(),CFG)

    def test_budget_before_inflation(self):
        raw=fixture();chunks=list(parse(raw).chunks)
        i=next(i for i,(k,_) in enumerate(chunks) if k==b"acTL");chunks[i]=(b"acTL",pack(">II",129,0))
        with self.assertRaises(GameAssetError):parse(SIGNATURE+b"".join(chunk(k,d) for k,d in chunks))

    def test_sdk_metadata_validation_uses_closed_variant(self):
        from scriptneko.game_assets import GameAssetRegistry
        registry=GameAssetRegistry();registry.register_image_codec(NativeApngImage())
        registry.validate_image_config(NativeApngImage.codec_id,CFG,version="1.0.0")
        with self.assertRaises(GameAssetError):
            registry.validate_image_config(NativeApngImage.codec_id,{"variant":"unknown"},version="1.0.0")


if __name__ == "__main__": unittest.main()
