# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from unittest import TestCase
from plugins.vn_nosleep_msgpack.somnium2_mixed import Somnium2MixedPackage,Somnium2MixedText,CONFIG,VARIANT
from plugins.vn_nosleep_msgpack.somnium2 import ASSETS,CODE
from plugins.vn_nosleep_msgpack.linked_text import projection
from scriptneko.sdk import NativePackageContext,GameAssetError
from test_psync_zero_map import fixture
from test_somnium2_native_links import sample,packed

class SomniumMixedTests(TestCase):
 def test_same_linked_contract_preserves_both_native_wire_formats(self):
  codec=Somnium2MixedText()
  for raw in (fixture(),packed({'001_001':'Owned first','001_002':'Owned second'})):
   projected=projection(raw,{'001_001':'Ari'});before=codec.parse(projected,CONFIG)
   self.assertEqual(before.format_id,codec.format_id);self.assertEqual(codec.render(before,{},CONFIG),projected)
   changed=codec.render(before,{before.units[0].key:'Longer owned translation'},CONFIG);after=codec.parse(changed,CONFIG)
   self.assertEqual((after.units[0].source,after.units[0].speaker),('Longer owned translation','Ari'))
 def test_native_package_mixes_sources_preserves_code_and_actor(self):
  package=Somnium2MixedPackage();config=dict(variant=VARIANT,language='en');context=NativePackageContext('en','pl')
  name=ASSETS+'Text/en/Scene';code=CODE+'Scene.code';sources={name:BytesIO(fixture()),code:BytesIO(sample())}
  index=package.inspect(sources,config,context=context);out=BytesIO();package.read_member(sources,index,index.members[0].key,out,config,context=context)
  text=Somnium2MixedText();doc=text.parse(out.getvalue(),CONFIG);target=text.render(doc,{doc.units[0].key:'Native growth'},CONFIG)
  outputs={n:BytesIO() for n in sources};package.rebuild(sources,index,{index.members[0].key:BytesIO(target)},outputs,config,context=context)
  self.assertEqual(outputs[code].getvalue(),sources[code].getvalue());fresh=package.inspect(outputs,config,context=context);body=BytesIO();package.read_member(outputs,fresh,fresh.members[0].key,body,config,context=context)
  self.assertEqual((text.parse(body.getvalue(),CONFIG).units[0].source,text.parse(body.getvalue(),CONFIG).units[0].speaker),('Native growth','Ari'))
  with self.assertRaises(GameAssetError):package.inspect(sources,dict(config,variant='unknown'),context=context)
