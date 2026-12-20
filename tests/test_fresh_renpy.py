# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from unittest import TestCase
from PIL import Image
from scriptneko.sdk import GameAssetError, FormatError, decode_png_rgba, encode_rgba_png
from plugins.vn_renpy_fresh import english,gif


def example():
    out=BytesIO()
    with Image.frombytes('P',(4,1),b'\0\1\2\1') as im:
        im.putpalette(bytes((42,0,0,0,42,0,0,0,42,0,0,0)))
        im.save(out,format='GIF',optimize=False,transparency=3,duration=110,disposal=1)
    return out.getvalue()


class FreshEnglishTest(TestCase):
    def test_speakers_and_controls(self):
        codec=english.English()
        raw=b'\xef\xbb\xbftranslate english scene_a:\r\n    # source\r\n    Kav "Test [id]"\r\ntranslate english strings:\r\n    old "Original"\r\n    new "Page {}"\r\n'
        doc=codec.parse(raw,english.CONFIG)
        self.assertEqual([(u.speaker,u.source) for u in doc.units],[('Kav','Test [id]'),(None,'Page {}')])
        self.assertEqual(codec.render(doc,{},english.CONFIG),raw)
        out=codec.render(doc,{doc.units[1].key:'Strona {}'},english.CONFIG)
        self.assertTrue(out.startswith(raw.split(b'Page')[0]))
        self.assertEqual(codec.parse(out,english.CONFIG).units[1].source,'Strona {}')
        for u in doc.units:
            with self.assertRaises(FormatError):codec.render(doc,{u.key:'lost'},english.CONFIG)

    def test_foreign_input(self):
        codec=english.English()
        for bad in (b'translate english strings:\n    new "orphan"',b'translate english ex:\n    Other "ignored"',b'translate french ex:\n    Kav "non"',b'translate english ex:\n    $ test = 1'):
            with self.assertRaises(FormatError):codec.parse(bad,english.CONFIG)


class FreshGifTest(TestCase):
    def test_palette_timing(self):
        c=gif.Rectangles();raw=example()
        doc=c.decode(raw,gif.CONFIG)
        frame,=doc.frames
        self.assertEqual(c.encode(doc,{},gif.CONFIG),raw)
        replacement=gif.sample(raw)
        out=c.encode(doc,{frame.frame_id:replacement},gif.CONFIG)
        self.assertNotEqual(raw,out)
        self.assertEqual(c.decode(out,gif.CONFIG).frames[0].png,replacement)
        self.assertEqual(raw[:doc.state[0][4]],out[:doc.state[0][4]])
        self.assertEqual(Image.open(BytesIO(out)).info['duration'],110)
        bad=encode_rgba_png(4,1,bytes([99,10,20,255])*4)
        with self.assertRaises(GameAssetError):c.encode(doc,{frame.frame_id:bad},gif.CONFIG)

    def test_reject_malformed(self):
        raw=example()
        c=gif.Rectangles()
        for bad in (None,raw[:-1],raw+b';',raw[:6]+bytes(4)+raw[10:],raw[:20]):
            with self.assertRaises(GameAssetError):c.decode(bad,gif.CONFIG)
