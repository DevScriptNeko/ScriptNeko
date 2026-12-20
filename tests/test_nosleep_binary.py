"""Portable, synthetic tests only; prototype is not a supported SDK plugin."""
import random, unittest, sys
from pathlib import Path
from plugins.vn_nosleep_msgpack import binary as p

class CodecTest(unittest.TestCase):
 def test_literal_lengths(self):
  randomizer=random.Random(42)
  for n in (5,14,15,16,254,255,256,270,511,4096,65536):
   data=randomizer.randbytes(n)
   self.assertEqual(p.inflate(p.literal(data),n),data)
   self.assertEqual(p.unpack(p.pack_literal(data)),data)
 def test_overlapping_match(self):
  self.assertEqual(p.inflate(b'\x11a\x01\x00\x50aaaaa',11),b'a'*11)
 def test_long_match_band_phase_and_distant_short_ranges(self):
  for distance,count in ((7,200000),(3,70000),(60000,4),(60000,60000),(65535,65535)):
   with self.subTest(distance=distance,count=count):
    seed=random.Random(distance).randbytes(distance)
    raw=bytes([(min(distance,15)<<4)|min(count-4,15)])
    if distance>=15:
     size=distance-15;raw+=b'\xff'*(size//255)+bytes([size%255])
    raw+=seed+distance.to_bytes(2,'little')
    if count-4>=15:
     size=count-19;raw+=b'\xff'*(size//255)+bytes([size%255])
    raw+=p.literal(b'OWNEDTAIL')
    expected=seed+(seed*(count//distance+1))[:count]+b'OWNEDTAIL'
    self.assertEqual(p.inflate(raw,len(expected)),expected)
 def test_malformed_lz4(self):
  for data,n in ((b'\x00\x00\x00',4),(b'\x00\x02\x00',4),(b'\xf0',15),(b'\x10',1),(b'\x00',2),(b'\x10a',9999999)):
   with self.subTest(data=data),self.assertRaises(p.Refused):p.inflate(data,n)
 def test_untouched_nonplain(self):
  raw=b'\x82\xa1a\xa5Hello\xa1b\xa4<x>!'
  out=p.edit(raw,{'a':'Goodbye'})
  self.assertEqual([(k,v) for k,v,_,_ in p.read_map(p.unpack(out))],[('a','Goodbye'),('b','<x>!')])
  self.assertEqual(p.edit(raw,{}),raw)
  self.assertEqual(p.edit(raw,{'a':'Hello'}),raw)
  with self.assertRaises(p.Refused):p.edit(raw,{'b':'No'})
  with self.assertRaises(p.Refused):p.edit(raw,{'a':'<b>'})
  with self.assertRaises(p.Refused):p.edit(raw,{'x':'No'})
 def test_invalid_map(self):
  for raw in (b'\x82\xa1a\xa1x\xa1a\xa1y',b'\x81\xa1a\xa1x\x00',b'\x81\xa1a\xc0',b'\x81\xa0\xa1x',b'\x81\xa1a\xa1\xff'):
   with self.subTest(raw=raw),self.assertRaises(p.Refused):p.read_map(raw)
 def test_oversized_claims(self):
  for raw in (b'\xdf\xff\xff\xff\xff',b'\x81\xdb\xff\xff\xff\xff',b'\x92\xd6\x62\xce\xff\xff\xff\xff\xc4\x00'):
   with self.subTest(raw=raw),self.assertRaises(p.Refused):
    if raw[0]==0x92:p.unpack(raw)
    else:p.read_map(raw)
 def test_reject_random_input_safely(self):
  rng=random.Random(1234)
  for _ in range(1000):
   data=rng.randbytes(rng.randrange(1,128))
   try:p.read_map(p.unpack(data))
   except p.Refused:pass
 def test_bounds(self):
  for raw in (b'',b'\x92\xd4\x61\x00\xc4\x00',b'\x92\xd4\x62\x00\xc4\x00',b'\x92\xd4\x62\x7f\xc4\x00',b'\x81'+b'\x00'*p.LIMIT):
   with self.subTest(raw=raw[:16]),self.assertRaises(p.Refused):p.unpack(raw)

if __name__=='__main__':unittest.main()
