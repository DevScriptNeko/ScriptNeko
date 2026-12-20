# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import sys,struct,unittest,bz2
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here.parent/'plugins/engines'),str(here.parent/'src')]
from vn_cosmic_wheel import qoi as q
from vn_cosmic_wheel import text,display
del sys.path[:2]
from scriptneko.sdk import FormatError,GameAssetError,encode_rgba_png
def wrap(body,w,h):
    return struct.pack('<4sHHI',b'2zoq',w,h,len(body)+12)+bz2.compress(struct.pack('<4sHHI',b'fioq',w,h,len(body))+body)

class TestCosmic(unittest.TestCase):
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
            if size<=2048:self.assertEqual(q.native(wrap(target[:k],size,1))[2],v)
            self.assertEqual(q.encode_loop(v,target),k)
            temp=bytearray(size*4)
            self.assertEqual(q.inflate(b'\0'*12+target[:k],temp,bytearray(256)),4*size)
            self.assertEqual(v,temp)
    def test_invalid_images(self):
        for bad in (wrap(b'\xff',1,1),wrap(b'\x60',1,1),wrap(b'\x41',1,1),wrap(b'\x40',1,2),wrap(b'\x40',1,1)+b'x'):
            with self.assertRaises(GameAssetError):q.native(bad)

    def test_image(self):
        before=bytearray(b'\3\4\5\0'*1024)
        img=q.write(32,32,before)
        codec=q.Atlas()
        doc=codec.decode(img,q.QCFG)
        self.assertEqual(len(doc.frames),1)
        self.assertEqual(codec.encode(doc,{},q.QCFG),img)
        pixels=bytes([1,1,1,1])*1024
        png=encode_rgba_png(32,32,pixels)
        new=codec.encode(doc,{doc.frames[0].frame_id:png},q.QCFG)
        self.assertEqual(q.native(new)[2],pixels)
        with self.assertRaises(GameAssetError):codec.encode(doc,{'wrong':png},q.QCFG)
        with self.assertRaises(GameAssetError):q.native(img[:8]+bytes(4)+img[12:])
    def test_bad_text(self):
        with self.assertRaises(FormatError):text.Dialogue().parse(b'bad',text.CONFIG)
        with self.assertRaises(FormatError):display.Display().parse(bytes(display.SIZE),display.SCFG)
    def test_branch(self):
        from collections import Counter,defaultdict
        s='[VAR:NF_Fortuna]%opening%[QUESTION:%yes%|FLAG=LEFT|%no%|RIGHT][SETMARKER:LEFT][VAR:NF_Eva]%left%[GOTOMARKER:JOIN][SETMARKER:RIGHT][VAR:NF_Yu]%right%[SETMARKER:JOIN]%both%'
        refs=defaultdict(set);choices=set();counts=Counter()
        text.analyze('demo.ute',s,{'%opening%','%yes%','%no%','%left%','%right%','%both%'},refs,choices,counts)
        self.assertEqual(choices,{'%yes%','%no%'})
        self.assertEqual(refs['%left%'],{'Eva'})
        self.assertEqual(refs['%right%'],{'Yu-ënia'})
        self.assertEqual(refs['%both%'],{None})
        self.assertEqual(counts['conditioned_choice_targets'],1)
        self.assertEqual(counts['conflict_occurrences'],1)

if __name__=='__main__':unittest.main()
