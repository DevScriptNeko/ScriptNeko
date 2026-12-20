"""Owned inert RPYC display/prompt fixtures; no Ren'Py or pickle execution."""
from dataclasses import replace
import struct
import unittest
from plugins.vn_renpy_container.compiled import RPC2_VARIANT
from plugins.vn_renpy_container.compiled_ui import CompiledDisplayText,string_positions
from scriptneko.sdk import FormatError
from scriptneko.formats import FormatRegistry
from test_rewrite_rpyc import text,byte_string,mapping,sequence,record,say,fixture

VARIANT='rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2'
CFG={'variant':VARIANT}
def object_record(module,name,state):return b'c'+module.encode()+b'\n'+name.encode()+b'\n)\x81'+state+b'b'
def display(expr,kind='Text'):
 obj=object_record('renpy.sl2.slast','SLDisplayable',mapping([
  ('displayable',b'crenpy.text.text\n'+kind.encode()+b'\n'),('positional',sequence([text(expr)]))]))
 return record('Screen',[('screen',obj)])
def prompt(source):
 code=object_record('renpy.ast','PyCode',b'(K\x01'+text(source)+text('owned-location')+text('exec')+b't')
 return record('Python',[('code',code),('store',text('store'))])
def expr(value):return b'crenpy.ast\nPyExpr\n'+text(value)+text('owned.rpy')+b'K\x01\x87\x81'
def screen_call_fixture(*,condition=False):
 parameters=object_record('renpy.ast','ParameterInfo',mapping([('positional',sequence([text('title')])),('parameters',sequence([]))]))
 label=object_record('renpy.sl2.slast','SLDisplayable',mapping([('displayable',b'crenpy.text.text\nText\n'),('positional',sequence([expr('title')]))]))
 children=[label]
 if condition:children.append(object_record('renpy.sl2.slast','SLIf',mapping([('entries',sequence([expr('title == "admin"')]))])))
 target=object_record('renpy.sl2.slast','SLScreen',mapping([('name',text('owned_page')),('parameters',parameters),('children',sequence(children))]))
 arguments=object_record('renpy.ast','ArgumentInfo',mapping([('arguments',sequence([b'N'+expr('_("Owned page title")')+b'\x86']))]))
 caller=object_record('renpy.sl2.slast','SLUse',mapping([('target',text('owned_page')),('args',arguments)]))
 return fixture([record('Screen',[('screen',target)]),record('Screen',[('screen',caller)])],variant=VARIANT)

class UiTests(unittest.TestCase):
 def setUp(self):self.codec=CompiledDisplayText()
 def test_cinderella_native_player_labels_and_prompt_share_rebuild(self):
  raw=fixture([say(text('Owned story'),who='pn'),say(text('Owned variant'),who='pns'),
               display('"Owned label"'),prompt('name = renpy.input("Owned prompt", length=10)')],variant=RPC2_VARIANT)
  plain={'variant':RPC2_VARIANT}
  cfg={**plain,'names':{'pn':'[player_name]','pns':'[player_name]'},
       'definitions':{'characters.rpyc':'2'*64}}
  baseline=self.codec.parse(raw,plain)
  doc=self.codec.parse(raw,cfg)
  self.assertEqual([u.key for u in doc.units],[u.key for u in baseline.units])
  self.assertEqual([u.speaker for u in doc.units],['[player_name] [pn]','[player_name] [pns]',None,None])
  self.assertEqual(self.codec.render(doc,{},cfg),raw)
  out=self.codec.render(doc,{doc.units[0].key:'Edited story',doc.units[3].key:'Edited prompt'},cfg)
  fresh=self.codec.parse(out,cfg)
  self.assertEqual([u.source for u in fresh.units],['Edited story','Owned variant','Owned label','Edited prompt'])
  self.assertEqual([u.speaker for u in fresh.units],[u.speaker for u in doc.units])
  self.assertEqual([u.speaker for u in self.codec.parse(out,plain).units],['pn','pns',None,None])
  for invalid in ({**plain,'names':cfg['names']},{**cfg,'definitions':{'character.rpyc':'unknown'}},
                  {**cfg,'variant':VARIANT}):
   with self.subTest(config=invalid),self.assertRaises(FormatError):self.codec.parse(raw,invalid)
 def test_cinderella_tagged_display_scope_is_opt_in_and_pair_exact(self):
  def show(program,tag,*,mirror=None):
   name=b'('+text(program if mirror is None else mirror)+b't'
   spec=b'('+name+expr(program)+tag+sequence([])+b'NN'+sequence([])+b't'
   return record('Show',[('imspec',spec),('atl',b'N')])
  program='VBox(Text(_("Owned label")), Text("Owned caption"))'
  raw=fixture([show(program,byte_string('owned_tag')),show(program,b'N'),
               show(program,byte_string('other_tag'),mirror='mismatch')],variant=RPC2_VARIANT)
  old={'variant':RPC2_VARIANT}
  cfg={**old,'legacy_render_literals':True}
  self.assertFalse(self.codec.parse(raw,old).units)
  d=self.codec.parse(raw,cfg)
  self.assertEqual([u.source for u in d.units],['Owned label','Owned caption'])
  self.assertEqual(self.codec.render(d,{},cfg),raw)
  out=self.codec.render(d,{d.units[0].key:'Translated label'},cfg)
  self.assertEqual([u.source for u in self.codec.parse(out,cfg).units],['Translated label','Owned caption'])
  self.assertFalse(self.codec.parse(out,old).units)
  for variant in (RPC2_VARIANT,VARIANT):
   with self.assertRaises(FormatError):self.codec.validate_config({'variant':variant,'legacy_render_literals':1})
  with self.assertRaises(FormatError):self.codec.validate_config({'variant':VARIANT,'legacy_render_literals':True})
 def test_actual_format_registry_contract(self):
  registry=FormatRegistry();registry.register(self.codec)
  raw=fixture([display('"Owned registry UI"')],variant=VARIANT);d=registry.parse(self.codec.format_id,raw,CFG)
  self.assertEqual(registry.render(d,{},CFG),raw)
 def test_ui_only_menu_caption_uses_parent_alias_guards(self):
  menu=record('Menu',[('items',sequence([text('Owned menu')+b'N'+sequence([])+b'\x87']))])
  raw=fixture([say(text('Owned story')),menu],variant=VARIANT);cfg={**CFG,'projection':'ui-only'}
  d=self.codec.parse(raw,cfg);self.assertEqual([u.source for u in d.units],['Owned menu'])
  self.assertEqual(self.codec.parse(self.codec.render(d,{d.units[0].key:'Changed menu'},cfg),cfg).units[0].source,'Changed menu')
 def test_mixed_base_display_prompt_fresh(self):
  raw=fixture([say(text('Owned dialogue')),display('_("Owned menu")'),prompt('name = renpy.input("Owned prompt", length=10)')],variant=VARIANT)
  doc=self.codec.parse(raw,CFG)
  self.assertEqual([u.source for u in doc.units],['Owned dialogue','Owned menu','Owned prompt'])
  self.assertEqual(self.codec.render(doc,{},CFG),raw)
  targets={u.key:u.source+' ✓' for u in doc.units};out=self.codec.render(doc,targets,CFG)
  self.assertEqual([u.source for u in self.codec.parse(out,CFG).units],list(targets.values()))
  self.assertEqual(self.codec.parse(raw,CFG).units,doc.units)
 def test_non_text_display_unknown_expression_and_python_opaque(self):
  raw=fixture([display('"asset.png"','Image'),display('lookup("do not expose")'),prompt('secret = "opaque"')],variant=VARIANT)
  self.assertEqual(self.codec.parse(raw,CFG).units,())
 def test_controls_and_snapshot_forgery_rejected(self):
  raw=fixture([display('"Owned [name] {b}label{/b}"')],variant=VARIANT);d=self.codec.parse(raw,CFG)
  self.assertEqual(len(d.units),1)
  with self.assertRaises(FormatError):self.codec.render(d,{d.units[0].key:'lost controls'},CFG)
  with self.assertRaises(FormatError):self.codec.render(replace(d,units=(replace(d.units[0],source='forged'),)),{},CFG)
  with self.assertRaises(FormatError):self.codec.render(d,{'forged':'x'},CFG)
 def test_unicode_ast_offsets_and_injection_escaped(self):
  self.assertEqual(string_positions('x="é"; answer=renpy.input("Prompt")','input'),((26,34,'Prompt'),))
  raw=fixture([prompt('x="é"; answer=renpy.input("Prompt")')],variant=VARIANT);d=self.codec.parse(raw,CFG)
  target='"; malicious(); #'
  self.assertEqual(self.codec.parse(self.codec.render(d,{d.units[0].key:target},CFG),CFG).units[0].source,target)
 def test_nondefault_lock_rejected(self):
  raw=fixture([display('"label"')],variant=VARIANT,key='closed')
  with self.assertRaises(FormatError):self.codec.parse(raw,CFG)
 def test_alias_program_literal_not_editable(self):
  # One Unicode opcode reused as an opaque second field is not an exclusive UI source.
  obj=object_record('renpy.sl2.slast','SLDisplayable',mapping([
   ('displayable',b'crenpy.text.text\nText\n'),('positional',sequence([text('"Owned"')+b'q\x01'])),('opaque',b'h\x01')]))
  raw=fixture([record('Screen',[('screen',obj)])],variant=VARIANT)
  self.assertEqual(self.codec.parse(raw,CFG).units,())
 def test_entire_display_object_opaque_alias_rejected(self):
  obj=(b'crenpy.sl2.slast\nSLDisplayable\n)\x81q\x01'+mapping([
   ('displayable',b'crenpy.text.text\nText\n'),('positional',sequence([text('"Owned"')]))])+b'b')
  raw=fixture([record('Screen',[('screen',obj)]),record('Python',[('opaque',b'h\x01')])],variant=VARIANT)
  self.assertEqual(self.codec.parse(raw,CFG).units,())
 def test_nested_shadowed_renpy_prompt_opaque(self):
  raw=fixture([prompt('def function(renpy):\n    return renpy.input("Opaque nested call")')],variant=VARIANT)
  self.assertEqual(self.codec.parse(raw,CFG).units,())
 def test_empty_translation_uses_old_prompt_without_changing_lookup_key(self):
  row=record('TranslateString',[('old',text('Owned lookup [name]')),('new',text('')),('language',text('english'))])
  raw=fixture([say(text('Owned line')),row],variant=VARIANT);d=self.codec.parse(raw,CFG)
  self.assertEqual([u.source for u in d.units],['Owned line','Owned lookup [name]'])
  self.assertEqual(self.codec.render(d,{},CFG),raw)
  edited=self.codec.render(d,{d.units[1].key:'Edited lookup [name]'},CFG);fresh=self.codec.parse(edited,CFG)
  self.assertEqual([(u.key,u.source) for u in fresh.units],[(d.units[0].key,'Owned line'),(d.units[1].key,'Edited lookup [name]')])
  with self.assertRaises(FormatError)as error:self.codec.render(d,{d.units[1].key:''},CFG)
  self.assertEqual(error.exception.diagnostic.code,'clear_unsupported')
  self.assertEqual(self.codec.render(d,{},CFG),raw)
 def test_control_only_UI_clear_is_explicitly_rejected(self):
  raw=fixture([display('"{b}Owned label{/b}"')],variant=VARIANT);d=self.codec.parse(raw,CFG)
  with self.assertRaises(FormatError)as error:self.codec.render(d,{d.units[0].key:'{b}{/b}'},CFG)
  self.assertEqual(error.exception.diagnostic.code,'clear_unsupported')
 def test_explicit_equal_source_fill_has_narrow_native_validator(self):
  raw=fixture([record('TranslateString',[('old',text('Owned lookup')),('new',text('')),('language',text('english'))])],variant=VARIANT)
  d=self.codec.parse(raw,CFG);filled=self.codec.render(d,{d.units[0].key:d.units[0].source},CFG)
  self.assertNotEqual(raw,filled);self.assertEqual(self.codec.parse(filled,CFG).units,d.units)
  self.assertIsNone(self.codec.validate_native_replacement(filled,raw,CFG))
  with self.assertRaises(FormatError):self.codec.validate_native_replacement(filled[:-1]+bytes([filled[-1]^1]),raw,CFG)
  with self.assertRaises(FormatError):self.codec.validate_native_replacement(raw,filled,CFG)
 def test_screen_parameter_display_only_dataflow_and_condition_rejection(self):
  raw=screen_call_fixture();d=self.codec.parse(raw,CFG)
  self.assertEqual([u.source for u in d.units],['Owned page title'])
  out=self.codec.render(d,{d.units[0].key:'Changed page title'},CFG)
  self.assertEqual(self.codec.parse(out,CFG).units[0].source,'Changed page title')
  self.assertEqual(self.codec.parse(screen_call_fixture(condition=True),CFG).units,())
 def test_ui_only_projection_keeps_story_bytes(self):
  cfg={**CFG,'projection':'ui-only'};raw=fixture([say(text('Owned story')),display('"Owned UI"')],variant=VARIANT)
  d=self.codec.parse(raw,cfg);self.assertEqual([u.source for u in d.units],['Owned UI'])
  out=self.codec.render(d,{d.units[0].key:'Edited UI'},cfg)
  self.assertEqual([u.source for u in self.codec.parse(out,CFG).units],['Owned story','Edited UI'])
  with self.assertRaises(FormatError):self.codec.render(d,{},CFG)
 def test_native_text_format_controls_remain_exact(self):
  row=record('TranslateString',[('old',text('Page {} at %03d %lld')),('new',text('')),('language',text('english'))])
  raw=fixture([row],variant=VARIANT);d=self.codec.parse(raw,CFG)
  self.assertEqual(len(d.units),1)
  out=self.codec.render(d,{d.units[0].key:'Edited {} at %03d %lld'},CFG)
  self.assertEqual(self.codec.parse(out,CFG).units[0].source,'Edited {} at %03d %lld')
  with self.assertRaises(FormatError):self.codec.render(d,{d.units[0].key:'Edited {} at %03d %llu'},CFG)
 def test_native_page_default_and_file_time_labels(self):
  default=object_record('renpy.sl2.slast','SLDefault',mapping([('expression',expr('FilePageNameInputValue(pattern=_("Page {}"), auto=_("Auto"), quick=_("Quick"))'))]))
  raw=fixture([record('Screen',[('screen',default)]),display('FileTime(slot, format=_("{#file_time}%A %Y"), empty=_("Empty"))')],variant=VARIANT)
  d=self.codec.parse(raw,CFG);self.assertEqual([u.source for u in d.units],['Page {}','Auto','Quick','{#file_time}%A %Y','Empty'])
  out=self.codec.render(d,{u.key:u.source+' edited' for u in d.units},CFG)
  self.assertEqual([u.source for u in self.codec.parse(out,CFG).units],[u.source+' edited'for u in d.units])
 def test_exact_field_exclusion_is_stable_and_not_target_text_based(self):
  raw=fixture([display('"Owned first"'),display('"Owned second"')],variant=VARIANT);all_doc=self.codec.parse(raw,CFG)
  cfg={**CFG,'exclude_keys':[all_doc.units[0].key]};d=self.codec.parse(raw,cfg)
  self.assertEqual([u.source for u in d.units],['Owned second'])
  out=self.codec.render(d,{d.units[0].key:'Owned first'},cfg)
  self.assertEqual([u.source for u in self.codec.parse(out,cfg).units],['Owned first'])
  with self.assertRaises(FormatError):self.codec.parse(raw,{**CFG,'exclude_keys':['unknown']})

if __name__=='__main__':unittest.main()
