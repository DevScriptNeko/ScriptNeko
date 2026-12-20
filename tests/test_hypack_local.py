# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import io,sys,struct,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugins/engines'))
try:
 from vn_hypack_local import archive as a,cocotte as c,scene as s,song as g,pictures
finally:sys.path.pop(0)
from scriptneko.sdk import FormatError,GameAssetError,encode_rgba_png,decode_png_rgba

def raw_transform(text):
    rotations=sorted(text[p:]+text[:p] for p in range(len(text)))
    stream=struct.pack('<H',rotations.index(text))+bytes(row[-1] for row in rotations)
    ranks=bytearray()
    alphabet=list(range(256))
    for value in stream:
        ranks.append(alphabet.index(value))
        alphabet.remove(value)
        alphabet.insert(0,value)
    return struct.pack('<HH',4+len(ranks),len(text))+ranks

def package(data):
    stored=raw_transform(data)
    stored+=bytes(-len(stored)%16)
    header=struct.pack('<8sII',b'HyPack\0\x03',len(stored),1)
    payload=raw_transform(data)
    entry=struct.pack('<21s3sIIIBBHQ',b'sample',b'kgo',0,len(data),len(payload),2,1,a.crc(payload),0)
    body=header+stored+entry
    return body+struct.pack('<H',a.crc(body))

def demo():
    table=b''
    for value in ('[Guide]','Welcome!','Next line','Choose A','Choose B'):
        b=value.encode()+b'\0'
        b+=bytes(len(b)%2)
        table+=struct.pack('<H',len(b)+2)+b
    code=b''.join(struct.pack('<HIHH',1,i,64,65 if i<3 else 78) for i in (1,2,3))
    code+=b''.join(struct.pack('<HI',1,i) for i in (4,5,0,0))+struct.pack('<H',81)
    size=64+len(code)+(-len(code)%16)
    head=struct.pack('<4s15I',b'SA10',size+len(table)+(-len(table)%16),1,0,64,0,0,64,len(code),1,size,0,0,size,len(table),5)
    return head+code+bytes(-len(code)%16)+table+bytes(-len(table)%16)

class LocalHyPack(unittest.TestCase):
    def test_transform(self):
        for body in (b'a',b'abracadabra',demo()):
            self.assertEqual(c.unpack(bytes(raw_transform(body)),len(body)),body)
        with self.assertRaises(GameAssetError):c.unpack(b'\0'*8,100)

    def test_zero_rank_interval(self):
        # Directly choose a point in the arithmetic interval for 34 zero
        # ranks and an end marker. The entire vector fits the first epoch.
        width=2**31;digits=4
        for _ in range(34):
            if width<=2**23:width*=256;digits+=1
            width=1400*(width//4096)
        if width<=2**23:width*=256;digits+=1
        lo=4094*(width//4096)
        coded=b'\0'+(lo+width).to_bytes(digits,'big')
        self.assertEqual(c.unpack(struct.pack('<HH',len(coded)+4,32)+coded,32),bytes(32))
        with self.assertRaises(GameAssetError):c.unpack(struct.pack('<HH',len(coded)+4,31)+coded,31)

    def test_scene(self):
        fmt=s.Scene()
        doc=fmt.parse(demo(),s.CFG)
        self.assertEqual([u.speaker for u in doc.units],[None,'Guide','Guide',None,None])
        self.assertEqual(fmt.render(doc,{},s.CFG),doc.raw)
        translated=fmt.render(doc,{'label-0001':'Przewodnik','line-0002':'Miłego zwiedzania!'},s.CFG)
        self.assertEqual(fmt.parse(translated,s.CFG).units[2].speaker,'Przewodnik')
        for bad in ['[Guide]','bad%','\n']:
            with self.assertRaises(FormatError):fmt.render(doc,{'label-0001':bad},s.CFG)

    def test_archive(self):
        raw=package(demo());f=io.BytesIO(raw)
        arc=a.Archive()
        idx=arc.inspect(f,a.CFG)
        out=io.BytesIO()
        arc.rebuild(f,idx,{'entry-0':io.BytesIO(demo())},out,a.CFG)
        self.assertEqual(out.getvalue(),raw)
        out=io.BytesIO()
        arc.rebuild(f,idx,{'entry-0':io.BytesIO(b'revised')},out,a.CFG)
        check=arc.inspect(out,a.CFG)
        view=io.BytesIO()
        arc.read_member(out,check,'entry-0',view,a.CFG)
        self.assertEqual(view.getvalue(),b'revised')
        with self.assertRaises(GameAssetError):arc.inspect(io.BytesIO(raw[:-1]+bytes([raw[-1]^16])),a.CFG)
        with self.assertRaises(GameAssetError):arc.read_member(out,idx,'entry-0',io.BytesIO(),a.CFG)

    def test_song(self):
        fmt=g.Song()
        doc=fmt.parse(b'12,1.3,@EN,Hello, world,\r\n12,1.3,@JA,Other,\r\n',g.LYRICS)
        self.assertEqual(doc.units[0].source,'Hello, world')
        self.assertEqual(fmt.render(doc,{'caption-000':'Hi'},g.LYRICS),b'12,1.3,@EN,Hi,\r\n12,1.3,@JA,Other,\r\n')
        with self.assertRaises(FormatError):fmt.render(doc,{'caption-000':'@XX'},g.LYRICS)

    def test_bmp(self):
        raw=struct.pack('<2sI4xI',b'BM',1084,1078)+struct.pack('<IiiHHIIiiII',40,4,1,1,8,0,6,0,0,0,0)
        raw+=b''.join(bytes([i,i,i,0])for i in range(256))+b'\x01\x02\x03\x04\0\0'
        fmt=pictures.Pictures('vn_hypack_local:raster')
        cfg={'format':'bmp'}
        doc=fmt.decode(raw,cfg)
        self.assertEqual(fmt.encode(doc,{},cfg),raw)
        edited=fmt.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(4,1,b'\x08\x08\x08\xff'*4)},cfg)
        self.assertEqual(edited[:1078],raw[:1078])
        self.assertEqual(edited[1078:],b'\x08'*4+b'\0\0')

if __name__=='__main__':unittest.main()