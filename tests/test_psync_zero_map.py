# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import pack
from unittest import TestCase
from plugins.vn_nosleep_msgpack.zero_map import ZeroStringMap, VARIANT
from scriptneko.sdk import FormatError

def string(value):
 if value is None:return pack('<i',-1)
 data=value.encode();return pack('<i',len(data))+data

def fixture():
 # Both immutable hashes belong to bucket1, chain 1 -> 0.
 entries=[pack('<ii',3,-1)+string('001_001')+string('Owned first'),pack('<ii',5,0)+string('001_002')+string('Owned second')]
 inner=pack('<iiii',16+sum(map(len,entries)),2,16,16+len(entries[0]))+b''.join(entries)
 return pack('<iiiii',20+len(inner),2,2,-1,1)+inner

class ZeroMapTests(TestCase):
 def setUp(self):self.codec=ZeroStringMap();self.config=dict(variant=VARIANT)
 def test_grow_shrink_preserve_hash_chains_keys_and_other_values(self):
  raw=fixture();doc=self.codec.parse(raw,self.config)
  self.assertEqual(self.codec.render(doc,{},self.config),raw)
  for target in ('A','Longer owned replacement'):
   edited=self.codec.render(doc,{doc.units[0].key:target},self.config);fresh=self.codec.parse(edited,self.config)
   self.assertEqual([u.source for u in fresh.units],[target,'Owned second'])
   self.assertEqual(edited[4:20],raw[4:20])
 def test_cyclic_shared_or_missing_bucket_nodes_are_rejected(self):
  raw=fixture()
  for offset,value in ((16,0),(16,2),(4,1),(8,0),(20+16+4,1)):
   corrupted=bytearray(raw);corrupted[offset:offset+4]=pack('<i',value)
   with self.subTest(offset=offset,value=value),self.assertRaises(FormatError):self.codec.parse(bytes(corrupted),self.config)
 def test_unknown_metadata_snapshot_and_unsafe_targets_rejected(self):
  doc=self.codec.parse(fixture(),self.config)
  with self.assertRaises(FormatError):self.codec.render(replace(doc,units=()),{},self.config)
  for target in ('','unsafe\nline','[control]'):
   with self.subTest(target=target),self.assertRaises(FormatError):self.codec.render(doc,{doc.units[0].key:target},self.config)
