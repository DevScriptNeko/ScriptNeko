# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from plugins.vn_unity_container.somnium2_large import Somnium2LargeBundle
from plugins.vn_unity_container.circus_storage import CONFIG,Patch
from plugins.vn_unity_container.bundle_textures import RangeReader
from scriptneko.sdk import GameAssetError
from test_rewrite_unityfs import fixture

class SomniumLargeStorageTests(TestCase):
 def test_fixed_spans_keep_unaligned_native_data_and_opaque_nodes(self):
  for method in (0,3):
   raw=fixture([('owned',b'Owned changeable body'),('opaque',b'Owned opaque body')],format_version=7,engine='2020.3.30f1',metadata_method=3,block_method=method)
   codec=Somnium2LargeBundle()
   with patch.object(codec,'inspect',lambda source:codec._inspect(source,CONFIG)):
    source=BytesIO(raw);index=codec.inspect(source);pos=index.state.nodes[0].offset;output=BytesIO()
    codec.rebuild_blocks(source,index.state,(Patch(pos,pos+5,BytesIO(b'NEWQA'),0),),output)
    fresh_source=BytesIO(output.getvalue());fresh=codec.inspect(fresh_source);reader=RangeReader(fresh_source,codec,fresh)
    self.assertEqual(reader.read(pos,len(b'NEWQA changeable body')),b'NEWQA changeable body')
    original=RangeReader(BytesIO(raw),codec,index).read(0,index.state.expanded)
    expected=original[:pos]+b'NEWQA'+original[pos+5:]
    self.assertEqual(reader.read(0,len(expected)),expected)
    self.assertEqual(fresh.state.nodes,index.state.nodes)
    self.assertEqual(fresh.state.header_padding,index.state.header_padding)
    self.assertFalse(fresh.state.data_padding)
 def test_small_unqualified_sources_do_not_enter_large_codec(self):
  raw=fixture(format_version=7,engine='2020.3.30f1')
  with self.assertRaises(GameAssetError):Somnium2LargeBundle().inspect(BytesIO(raw))
