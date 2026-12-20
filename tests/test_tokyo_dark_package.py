"""Read-only review tests over owned synthetic XML, no game content."""
import sys,unittest,os
from hashlib import sha256
from io import BytesIO,UnsupportedOperation
from pathlib import Path
from unittest.mock import patch
root=Path(os.environ.get('SCRIPTNEKO_TEST_ROOT',Path(__file__).resolve().parents[1]))
sys.path[:0]=[str(root/'src'),str(root)]
from tests.profile_paths import use_staged_plugins
use_staged_plugins(project_stage=True)
from scriptneko.sdk import NativePackageContext,GameAssetError,FormatError,CodecRef,NativeFile,GamePackage,GameAssetRule,GameProfile
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.formats import FormatRegistry
from tempfile import TemporaryDirectory
from plugins.vn_tokyo_dark_selected.xml_dialogue import TokyoDarkXml,VARIANT as XVAR
from plugins.vn_tokyo_dark_selected.selected_format import DISPLAY_VARIANT,LEADING_TEXT_VARIANT,MULTILINE_VARIANT,SCENE_SYMBOL_VARIANT,SelectedXML,VARIANT as FVAR,wrap
from plugins.vn_tokyo_dark_selected import package as P
from plugins.vn_tokyo_dark_selected import selector
from plugins.vn_tokyo_dark_selected.selected_format import EXACT_NAMES_VARIANT,TV_CHOICE_VARIANT

class HideAlias:
 def __init__(self,target):self.target=target;self.p=0
 def fileno(self):raise UnsupportedOperation()
 def tell(self):return self.p
 def seek(self,n,whence=0):self.p=n if whence in (0,2) else self.p+n;return self.p
 def write(self,b):self.target.seek(self.p);n=self.target.write(b);self.p+=n;return n
 def truncate(self,n=None):return self.target.truncate(n)

class Audit(unittest.TestCase):
 def test_tv_choice_rejects_ambiguous_descendant_match(self):
  names=selector.TV_CHOICE_PATH.strip('/').split('/')
  choice=b'<TVscene><tvmo1><option1>Watch</option1></tvmo1></TVscene>'
  start=''.join(f'<{name}>' for name in names[:-3]).encode()
  end=''.join(f'</{name}>' for name in reversed(names[:-3])).encode()
  proof=(selector.TV_CHOICE_PATH,)
  fmt=SelectedXML()
  config={'variant':TV_CHOICE_VARIANT}
  local=fmt.parse(wrap(start+choice+end,proof,()),config)
  self.assertEqual([unit.source for unit in local.units],['Watch'])
  with self.assertRaises(FormatError):
   fmt.parse(wrap(start+choice+b'<other>'+choice+b'</other>'+end,proof,()),config)
 def test_shared_station_speaker_is_immutable_and_opt_in(self):
  xml=(b'<textscript><levels><kamakura3><ticketoffice>'
       b'<railworkername>Station attendant</railworkername><line>Welcome</line>'
       b'</ticketoffice></kamakura3></levels></textscript>')
  path='/textscript/levels/kamakura3/ticketoffice/line'
  raw=wrap(xml,(path,),((path,selector.RAILWORKER_NAME),))
  fmt=SelectedXML()
  config={'variant':EXACT_NAMES_VARIANT}
  with self.assertRaises(FormatError):
   fmt.parse(raw,{'variant':SCENE_SYMBOL_VARIANT})
  with self.assertRaises(FormatError):
   fmt.parse(wrap(xml,(path,selector.RAILWORKER_NAME),((path,selector.RAILWORKER_NAME),)),config)
  document=fmt.parse(raw,config)
  self.assertEqual([(unit.source,unit.speaker) for unit in document.units],[('Welcome','Station attendant')])
  edited=fmt.render(document,{document.units[0].key:'Good morning'},config)
  self.assertIn(b'<railworkername>Station attendant</railworkername>',edited)
 def test_dtd_and_xml_controls_refused(self):
  values=[b'<!DOCTYPE textscript [<!ENTITY e SYSTEM "file:///secret">]><textscript><levels><a>&e;</a></levels></textscript>',b'<!DOCTYPE textscript [<!ENTITY e "x">]><textscript><levels><a>&e;</a></levels></textscript>',b'<?go x?><textscript><levels><a>x</a></levels></textscript>',b'<textscript><levels><a k="v">x</a></levels></textscript>',b'<textscript xmlns="x"><levels><a>x</a></levels></textscript>']
  for v in values:
   with self.subTest(raw=v[:30]),self.assertRaises(FormatError):TokyoDarkXml().parse(v,{'variant':XVAR})
 def test_safe_rewrite_preserves_cdata(self):
  raw=b'<textscript><levels><one>Hello</one><two><![CDATA[opaque]]></two></levels></textscript>'
  proof=('/textscript/levels/one',);fmt=SelectedXML();doc=fmt.parse(wrap(raw,proof),{'variant':FVAR});self.assertEqual(len(doc.units),1)
  self.assertEqual(fmt.render(doc,{}, {'variant':FVAR}),doc.raw)
  changed=fmt.render(doc,{doc.units[0].key:'Alpha & Beta'}, {'variant':FVAR})
  self.assertEqual(changed,wrap(raw.replace(b'Hello',b'Alpha &amp; Beta'),proof))
 def test_display_scope_keeps_unselected_xml_and_legacy_behavior(self):
  raw=(b'<textscript><levels><one>Hello</one></levels>'
       b'<UI><yes>Continue</yes><hidden>unchanged</hidden></UI>'
       b'<KScredits><role>Illustration</role></KScredits></textscript>')
  paths=('/textscript/KScredits/role','/textscript/UI/yes','/textscript/levels/one')
  fmt=SelectedXML()
  config={'variant':DISPLAY_VARIANT}
  original=wrap(raw,paths,())
  with self.assertRaises(FormatError):
   fmt.parse(original,{'variant':FVAR})
  doc=fmt.parse(original,config)
  self.assertEqual([unit.source for unit in doc.units],['Hello','Continue','Illustration'])
  changed=fmt.render(doc,{doc.units[1].key:'Start & continue'},config)
  self.assertEqual(changed,wrap(raw.replace(b'Continue',b'Start &amp; continue'),paths,()))
 def test_display_handlers_require_expected_text_object_and_parameter(self):
  expression=[20,770,244,False,None,[[0,0]]]
  action=[0,50,None,0,False,[[7,expression]]]
  event=[0,0,0,0,0,[],[action]]
  self.assertTrue(selector.verify_display_handler(event,((0,0),),[['text',17]]))
  self.assertFalse(selector.verify_display_handler(event,((0,0),),[['other',23]]))
  self.assertFalse(selector.verify_display_handler(event,((0,1),),[['text',17]]))
  event[6].append([10,52,None,0,False,[[7,expression]]])
  self.assertFalse(selector.verify_display_handler(event,((0,0),),[['text',17]]))
 def test_multiline_preserves_physical_separators_and_refuses_extra_controls(self):
  raw=(b'<textscript><levels><one>Line\r\nsecond&#xA;third&#10;fourth</one>'
       b'<two>Original</two></levels></textscript>')
  paths=('/textscript/levels/one','/textscript/levels/two')
  fmt=SelectedXML()
  config={'variant':MULTILINE_VARIANT}
  doc=fmt.parse(wrap(raw,paths,()),config)
  self.assertEqual([u.source for u in doc.units],['Line\nsecond\nthird\nfourth','Original'])
  key=doc.units[0].key
  rewritten=fmt.render(doc,{key:'One & two\nSecond\nThird\nFourth'},config)
  expected=raw.replace(b'Line\r\nsecond&#xA;third&#10;fourth',b'One &amp; two\r\nSecond&#xA;Third&#10;Fourth')
  self.assertEqual(rewritten,wrap(expected,paths,()))
  for target in ('Missing line','Extra\nlines\nare\nnot\nallowed','Bad\r\nline\nline\nline'):
   with self.subTest(target=target),self.assertRaises(FormatError):
    fmt.render(doc,{key:target},config)
 def test_leading_text_edits_child_and_parent_independently(self):
  raw=(b'<textscript><levels><one>Parent<child>Child</child>\r\n</one>'
       b'<two>Before<child>Other</child> after</two>'
       b'<three><!-- opaque -->Before<child>Nested</child></three></levels></textscript>')
  paths=('/textscript/levels/one','/textscript/levels/one/child',
         '/textscript/levels/three','/textscript/levels/two')
  fmt=SelectedXML()
  config={'variant':LEADING_TEXT_VARIANT}
  doc=fmt.parse(wrap(raw,paths,()),config)
  self.assertEqual([unit.source for unit in doc.units],['Parent','Child'])
  output=fmt.render(doc,{doc.units[0].key:'Updated',doc.units[1].key:'New & child'},config)
  expected=raw.replace(b'Parent<child>Child',b'Updated<child>New &amp; child')
  self.assertEqual(output,wrap(expected,paths,()))
 def test_scene_symbols_are_scoped_preserved_and_xml_escaped(self):
  raw=(b'<textscript><levels><one>Open &lt;door&gt; [left]|right^</one></levels>'
       b'<KScredits><list>opaque [credit]</list></KScredits></textscript>')
  paths=('/textscript/KScredits/list','/textscript/levels/one')
  fmt=SelectedXML()
  cfg={'variant':SCENE_SYMBOL_VARIANT}
  doc=fmt.parse(wrap(raw,paths,()),cfg)
  self.assertEqual([u.source for u in doc.units],['Open <door> [left]|right^'])
  key=doc.units[0].key
  result=fmt.render(doc,{key:'Go <inside> [first]|second^'},cfg)
  edited=raw.replace(b'Open &lt;door&gt; [left]|right^',b'Go &lt;inside&gt; [first]|second^')
  self.assertEqual(result,wrap(edited,paths,()))
  with self.assertRaises(FormatError):
   fmt.render(doc,{key:'Go <inside> |[first] second^'},cfg)
 def make_package(self):
  data=b'owned data';runtime=b'owned runtime';xml=b'<textscript><levels><one>Hello</one><secret>private</secret></levels></textscript>'
  keys={P.DATA:data,P.RUNTIME:runtime,'package.nw/english.xml':xml};sources={k:BytesIO(v) for k,v in keys.items()}
  self.enterContext(patch.object(P,'DATA_SHA',sha256(data).hexdigest()));self.enterContext(patch.object(P,'RUNTIME_SHA',sha256(runtime).hexdigest()))
  self.enterContext(patch.object(P,'derive',return_value=(('/textscript/levels/one',),{})))
  codec=P.TokyoSelectedPackage();cfg={'variant':P.VARIANT,'language':'english'};ctx=NativePackageContext('en','pl');idx=codec.inspect(sources,cfg,context=ctx)
  return keys,sources,codec,cfg,ctx,idx
 def test_package_rejects_opaque_modification(self):
  keys,sources,codec,cfg,ctx,idx=self.make_package();xml=keys['package.nw/english.xml']
  bad=wrap(xml.replace(b'private',b'modified'),('/textscript/levels/one',));outputs={k:BytesIO() for k in keys}
  with self.assertRaises(GameAssetError):codec.rebuild(sources,idx,{'dialogue':BytesIO(bad)},outputs,cfg,context=ctx)
  self.assertTrue(all(s.getvalue()==b'' for s in outputs.values()))
  self.assertTrue(all(sources[k].getvalue()==v for k,v in keys.items()))
 def test_package_allows_canonical_edit(self):
  keys,sources,codec,cfg,ctx,idx=self.make_package();fmt=SelectedXML();v=wrap(keys['package.nw/english.xml'],('/textscript/levels/one',));doc=fmt.parse(v,{'variant':FVAR});good=fmt.render(doc,{doc.units[0].key:'Hi'}, {'variant':FVAR});outputs={k:BytesIO() for k in keys}
  codec.rebuild(sources,idx,{'dialogue':BytesIO(good)},outputs,cfg,context=ctx)
  self.assertEqual(outputs['package.nw/english.xml'].getvalue(),keys['package.nw/english.xml'].replace(b'Hello',b'Hi'))
  self.assertEqual(outputs[P.DATA].getvalue(),keys[P.DATA]);self.assertEqual(outputs[P.RUNTIME].getvalue(),keys[P.RUNTIME])
 def test_workspace_rejects_hidden_change_and_keeps_original_sources(self):
  keys,sources,codec,cfg,ctx,idx=self.make_package();registry=GameAssetRegistry();registry.register_package_codec(codec)
  fmt=SelectedXML();formats=FormatRegistry();formats.register(fmt);xml='package.nw/english.xml'
  files=tuple(NativeFile(k,sha256(v).hexdigest()) for k,v in keys.items())
  package=GamePackage(P.DATA,CodecRef(codec.codec_id,codec.version,cfg),files,(GameAssetRule(xml,'dialogue',CodecRef(fmt.format_id,fmt.version,{'variant':FVAR})),))
  profile=GameProfile('owned:tokyo','1.0.0','Owned','Owned','Owned',(package,))
  with TemporaryDirectory(prefix='owned-tokyo-guard-') as name:
   path=Path(name);work=create_workspace(sources,profile,path/'work',registry,formats,context=ctx,import_kinds=['dialogue'],reserve_bytes=0)
   item=work.manifest['assets'][0];bad=wrap(keys[xml].replace(b'private',b'modified'),('/textscript/levels/one',))
   with self.assertRaises(GameAssetError):export_workspace(work.root,path/'bad',registry,formats,document_replacements={item['document_path']:bad},reserve_bytes=0)
   self.assertFalse((path/'bad').exists());self.assertTrue(all(sources[k].getvalue()==v for k,v in keys.items()))
if __name__=='__main__':unittest.main()
