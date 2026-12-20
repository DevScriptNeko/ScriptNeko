# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from io import BytesIO
from struct import pack
from unittest import TestCase
from plugins.vn_unity_container.mermaid_package import MermaidDialoguePackage, SCENE, LOCALE, VARIANT, OFFSETS
from plugins.vn_unity_container.mermaid_text import MermaidHazyText, VARIANT as TEXT
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError, NativePackageContext
from test_rewrite_unity_serialized import fixture
from test_rewrite_unity_native_bundle import bundle


def textasset(name, body):
 out=b''
 for value in (name.encode(),body.encode()):
  out+=pack('<I',len(value))+value;out+=bytes(-len(out)%4)
 return out


def source(name, rows):
 objects=[(i,49,textasset(key,value)) for i,(key,value) in enumerate(rows,1)]
 objects.append((999,1,b'opaque owned structure'))
 native,_,_=fixture(objects,version=22,unity_version='6000.0.46f1')
 raw=b'P'*OFFSETS[name]+bundle([('CAB-owned',native)],method=3,version=8,engine='6000.0.46f1')
 return BytesIO(raw+bytes(-len(raw)%4))


class MermaidPackageTests(TestCase):
 def setUp(self):
  self.sources={SCENE:source(SCENE,[('owned_scene','1.adv.talker(id=owned,name="Native",txtid=actor_name)\n2.ui.openAdvText(WindowMessage:owned|txtid=owned_0001)\n')]),
   LOCALE:source(LOCALE,[('Hazy_Script_EN','owned_0001,Hello <b>world</b>\n'),('Hazy_Localization_EN','actor_name,Ari\n'),('Hazy_Script_JP','owned_0001,untouched locale\n')])}
  self.codec=MermaidDialoguePackage();self.config=dict(variant=VARIANT,language='en');self.context=NativePackageContext('en','pl');self.format=MermaidHazyText()
 def document(self, sources, index):
  body=BytesIO();self.codec.read_member(sources,index,'dialogue',body,self.config,context=self.context)
  return self.format.parse(body.getvalue(),dict(variant=TEXT))
 def test_host_write_only_growth_and_noop_preserve_readonly_scene(self):
  index=self.codec.inspect(self.sources,self.config,context=self.context);before=self.document(self.sources,index)
  self.assertEqual(before.units[0].speaker,'Ari')
  for edits in ({},{'dialogue':BytesIO(self.format.render(before,{'owned_0001':'Longer <b>translation</b>'},dict(variant=TEXT)))}):
   outputs={name:BytesIO() for name in self.sources};registry=GameAssetRegistry();registry.register_package_codec(self.codec)
   registry.rebuild_package(self.codec.codec_id,self.sources,index,edits,outputs,self.config,context=self.context,version='1.0.0')
   after=self.document(outputs,self.codec.inspect(outputs,self.config,context=self.context))
   self.assertEqual(after.units[0].source,'Longer <b>translation</b>' if edits else before.units[0].source)
   self.assertEqual(after.units[0].speaker,'Ari');self.assertEqual(outputs[SCENE].getvalue(),self.sources[SCENE].getvalue())
   if not edits:self.assertEqual(outputs[LOCALE].getvalue(),self.sources[LOCALE].getvalue())
 def test_forged_speaker_or_snapshot_is_rejected(self):
  index=self.codec.inspect(self.sources,self.config,context=self.context);before=self.document(self.sources,index)
  forged=before.raw.replace(b'Ari',b'Fake')
  with self.assertRaises(GameAssetError):self.codec.rebuild(self.sources,index,{'dialogue':BytesIO(forged)},{n:BytesIO() for n in self.sources},self.config,context=self.context)
  with self.assertRaises(GameAssetError):self.document(self.sources,replace(index,state=replace(index.state,localized_key='unknown')))
 def test_changed_scene_and_wrong_locale_are_rejected(self):
  index=self.codec.inspect(self.sources,self.config,context=self.context)
  with self.assertRaises(GameAssetError):self.codec.inspect(self.sources,self.config,context=NativePackageContext('ja','pl'))
  self.sources[SCENE].seek(0);self.sources[SCENE].write(b'Q')
  with self.assertRaises(GameAssetError):self.document(self.sources,index)
