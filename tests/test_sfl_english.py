# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import sys,struct,unittest,bz2
from plugins.vn_sfl import qoi as q
from plugins.vn_sfl import text,display
from scriptneko.sdk import FormatError,GameAssetError,encode_rgba_png
def wrap(body,w,h):
    return struct.pack('<4sHH',b'2zoq',w,h)+bz2.compress(struct.pack('<4sHHI',b'fioq',w,h,len(body))+body)

class TestSFL(unittest.TestCase):
    def test_packets(self):
        # RGBA, index, short and long runs, signed RGB and RGBA deltas, explicit alpha.
        parts=bytes([255,4,8,2,7,9,65,96,0,0x93,0xc1,0x1f,0xe0,0x04,0x21,0xf1,9])
        pixels=(bytes([4,8,2,7])*37+bytes([5,8,1,7,6,9,0,7,6,10,1,8,6,10,1,9]))
        native=wrap(parts,41,1)
        self.assertEqual(bytes(q.native(native)[2]),pixels)
        other=bytearray(len(pixels))
        self.assertEqual(q.inflate(b'\0'*12+parts,other,bytearray(256)),len(pixels))
        self.assertEqual(other,pixels)
    def test_repeated(self):
        for size in (1,2,32,33,34,65,8224,8225,8226,18000):
            v=bytearray(bytes((100,55,33,255))*size)
            target=bytearray(5*size)
            k=q.emit(v,target)
            if size<=4096:self.assertEqual(q.native(wrap(target[:k],size,1))[2],v)
            self.assertEqual(q.encode_loop(v,target),k)
            temp=bytearray(size*4)
            self.assertEqual(q.inflate(b'\0'*12+target[:k],temp,bytearray(256)),4*size)
            self.assertEqual(v,temp)
    def test_invalid_images(self):
        for bad in (wrap(b'\xff',1,1),wrap(b'\x60',1,1),wrap(b'\x41',1,1),wrap(b'\x40',1,2),wrap(b'\x40',1,1)+b'x'):
            with self.assertRaises(GameAssetError):q.native(bad)
    def test_tiling(self):
        before=bytearray(b'\3\4\5\0'*2049)
        img=q.write(2049,1,before)
        codec=q.Atlas()
        doc=codec.decode(img,q.QCFG)
        self.assertEqual(len(doc.frames),2)
        self.assertEqual(codec.encode(doc,{},q.QCFG),img)
        png=encode_rgba_png(1,1,bytes([1,1,1,1]))
        new=codec.encode(doc,{doc.frames[1].frame_id:png},q.QCFG)
        self.assertEqual(q.native(new)[2],before[:-4]+b'\1'*4)
        with self.assertRaises(GameAssetError):codec.encode(doc,{'wrong':png},q.QCFG)
    def test_bad_text(self):
        with self.assertRaises(FormatError):text.Dialogue().parse(b'bad',text.CONFIG)
        with self.assertRaises(FormatError):display.Display().parse(bytes(display.SIZE),dict(display.SCFG,source_names=display.SOURCE_NAMES))
        for bad in ('x;y','x[foo]','\x00','   ','x\r\nz'):
            with self.assertRaises(FormatError):text.visible(bad)

if __name__=='__main__':unittest.main()
