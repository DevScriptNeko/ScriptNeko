"""Owned host regression for exact protected native replacements."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import importlib.util
import os
from pathlib import Path
import sqlite3
import struct
import sys
from tempfile import TemporaryDirectory
from contextlib import nullcontext
from types import SimpleNamespace
import unittest

root=Path(os.environ.get('SCRIPTNEKO_TEST_ROOT', Path(__file__).resolve().parents[1]))
sys.path[:0]=[str(root/'src'),str(root/'tests'),str(root)]
from tests.profile_paths import use_staged_plugins
use_staged_plugins(project_stage=True)
from test_rewrite_unity_serialized import fixture
from plugins.vn_unity_container.serialized import SerializedArchiveCodec,VARIANT as SVARIANT
from plugins.vn_unity_wee_xml.format import WeeXmlFormat,VARIANT as WVARIANT
from plugins.vn_unity_tina_context.format import TinaContextFormat,VARIANT as TVARIANT
from plugins.vn_letter_sqlite.format import LetterSQLiteFormat,VARIANT as LVARIANT,DDL
from scriptneko.sdk import CodecRef,GameAssetRule,GameSource,GameProfile,NativePackageContext,GameAssetError,FormatError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.single_file import SingleFileArchiveCodec
from scriptneko.formats import FormatRegistry
from scriptneko.adapters.game_asset_exports import GameAssetExports
candidate=os.environ.get('SCRIPTNEKO_TEST_WORKSPACE')
if candidate:
 spec=importlib.util.spec_from_file_location('scriptneko.game_assets._integrity_candidate',candidate)
 workspace=importlib.util.module_from_spec(spec);sys.modules[spec.name]=workspace;spec.loader.exec_module(workspace)
else:
 import scriptneko.game_assets.workspace as workspace

def field(value):return struct.pack('<i',len(value))+value+bytes((-len(value))%4)
def blob(kind):
 if kind=='wee':
  raw=b'<document script="owned" lang="en"><row line="1"><character>Speaker</character><translation>First</translation></row><row line="2"><translation>Second</translation></row><row line="3"><translation>[unselected]</translation></row></document>'
  return field(b'owned')+field(raw),[field(b'owned')+field(raw.replace(a,b)) for a,b in ((b'script="owned"',b'script="other"'),(b'line="1"',b'line="9"'),(b'Speaker',b'Another'),(b'[unselected]',b'[changed]'))]
 if kind=='tina':
  raw=b'# owned note\nmsgctxt "owned.key"\nmsgstr "First"\nmsgctxt "second"\nmsgstr "Second"\nmsgctxt "opaque"\nmsgstr "[unselected]"\n'
  return field(b'owned')+field(raw),[field(b'owned')+field(raw.replace(a,b)) for a,b in ((b'owned.key',b'other.key'),(b'owned note',b'other note'),(b'[unselected]',b'[changed]'))]
 db=sqlite3.connect(':memory:');db.execute(DDL['ui'])
 db.executemany('INSERT INTO localized_texts VALUES (?,?,?,?,?)',[(f'owned-{i:04d}',('[control]' if i==399 else 'Source '+str(i)),'cn','ru','zh') for i in range(400)])
 db.commit();original=db.serialize();db.execute('UPDATE localized_texts SET "cn"=? WHERE TOKEN=?',('changed','owned-0000'));db.commit();cn=db.serialize()
 db.close();return original,[cn]

def prepare(kind):
 original,malicious=blob(kind)
 if kind in ('wee','tina'):
  version='2018.4.36f1' if kind=='wee' else '2017.4.25f1'
  native,_,_=fixture([(7,49,original),(8,1,b'owned opaque')],version=17,unity_version=version)
  archive=SerializedArchiveCodec();acfg={'variant':SVARIANT,'unity_version':version}
  fmt=WeeXmlFormat() if kind=='wee' else TinaContextFormat()
  fcfg={'variant':WVARIANT if kind=='wee' else TVARIANT,'unity_version':version,'language':'en'}
 else:
  native=original;archive=SingleFileArchiveCodec('owned:loose');acfg={'member_name':'owned.sq'}
  fmt=LetterSQLiteFormat();fcfg={'variant':LVARIANT,'dataset':'ui','column':'en'}
 member=archive.inspect(BytesIO(native),acfg).members[0]
 rule=GameAssetRule(member.name,'dialogue',CodecRef(fmt.format_id,fmt.version,fcfg))
 src=GameSource('owned/source',CodecRef(archive.codec_id,archive.version,acfg),(rule,),sha256(native).hexdigest())
 profile=GameProfile('owned:guard','1.0.0','Owned','Owned','Owned',(src,))
 assets=GameAssetRegistry();assets.register_archive_codec(archive);formats=FormatRegistry();formats.register(fmt)
 return original,malicious,native,archive,acfg,fmt,fcfg,src,profile,assets,formats,member

class GuardTests(unittest.TestCase):
 def test_metadata_and_unselected_fields_rejected_but_multi_edit_allowed(self):
  for kind in ('wee','tina','letter'):
   with self.subTest(kind=kind),TemporaryDirectory(prefix='owned-canonical-guard-') as name:
    original,malicious,native,archive,acfg,fmt,fcfg,src,profile,assets,formats,member=prepare(kind)
    folder=Path(name);work=workspace.create_workspace({src.name:BytesIO(native)},profile,folder/'work',assets,formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
    item=work.manifest['assets'][0];doc=fmt.parse(original,fcfg)
    changes={u.key:'Changed '+str(i) for i,u in enumerate(doc.units[:2])}
    candidate=fmt.render(doc,changes,fcfg)
    result=workspace.export_workspace(work.root,folder/'ok',assets,formats,document_replacements={item['document_path']:candidate},reserve_bytes=0)
    output=(result.root/src.name).read_bytes();idx=archive.inspect(BytesIO(output),acfg);sink=BytesIO();archive.read_member(BytesIO(output),idx,member.key,sink,acfg)
    self.assertEqual(sink.getvalue(),candidate)
    for i,forged in enumerate(malicious):
     with self.subTest(kind=kind,forged=i),self.assertRaises(GameAssetError):
      workspace.export_workspace(work.root,folder/f'bad{i}',assets,formats,document_replacements={item['document_path']:forged},reserve_bytes=0)
     self.assertFalse((folder/f'bad{i}').exists())
 def test_sqlite_reverse_order_is_checked_logically_and_canonicalized(self):
  original,_,native,archive,acfg,fmt,fcfg,src,profile,assets,formats,member=prepare('letter')
  doc=fmt.parse(original,fcfg)
  changes=[(u.key,('Translated '+str(i)+' ')+('x'*(100+(i%17)*211))) for i,u in enumerate(doc.units)]
  canonical=fmt.render(doc,dict(changes),fcfg);reverse=fmt.render(doc,dict(reversed(changes)),fcfg)
  self.assertNotEqual(canonical,reverse)
  fmt.validate_native_replacement(reverse,canonical,fcfg)
  with TemporaryDirectory(prefix='owned-sqlite-order-') as name:
   folder=Path(name);work=workspace.create_workspace({src.name:BytesIO(native)},profile,folder/'work',assets,formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
   item=work.manifest['assets'][0]
   result=workspace.export_workspace(work.root,folder/'ok',assets,formats,document_replacements={item['document_path']:reverse},reserve_bytes=0)
   self.assertEqual((result.root/src.name).read_bytes(),canonical)
 def test_sqlite_validator_checks_rowid_schema_and_unselected_columns(self):
  original,_,_,_,_,fmt,fcfg,_,_,_,_,_=prepare('letter')
  db=sqlite3.connect(':memory:');db.deserialize(original)
  for statement in ('UPDATE localized_texts SET rowid=50000 WHERE TOKEN="owned-0000"',
                    'UPDATE localized_texts SET TOKEN="changed" WHERE TOKEN="owned-0000"',
                    'UPDATE localized_texts SET "cn"="changed" WHERE TOKEN="owned-0000"',
                    'UPDATE localized_texts SET "en"="[changed]" WHERE TOKEN="owned-0399"',
                    'CREATE TABLE extra (data TEXT)',
                    'PRAGMA user_version=7'):
   with self.subTest(statement=statement):
    db.deserialize(original);db.execute(statement);db.commit();candidate=db.serialize()
    with self.assertRaises(FormatError):fmt.validate_native_replacement(candidate,original,fcfg)
  db.close()
 def test_editor_export_capture_orders_rows_by_native_units(self):
  original,_,native,archive,acfg,fmt,fcfg,src,profile,assets,formats,member=prepare('letter')
  doc=fmt.parse(original,fcfg)
  changes={u.key:'Edited '+str(i)+' '+('x'*(100+i%17*211)) for i,u in enumerate(doc.units)}
  rows=[{'unit_id':u.key,'source_text':u.source,'speaker':u.speaker,'target_text':changes[u.key]} for u in reversed(doc.units)]
  with TemporaryDirectory(prefix='owned-adapter-order-') as name:
   folder=Path(name);work=workspace.create_workspace({src.name:BytesIO(native)},profile,folder/'work',assets,formats,context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
   item=work.manifest['assets'][0];state={'documents':[{'path':item['document_path'],'entries':rows}],'images':[],'import_kinds':['dialogue']}
   runtime=SimpleNamespace(templates=SimpleNamespace(registry=formats),project_work=lambda:nullcontext(None))
   imports=SimpleNamespace(runtime=runtime,_guard=lambda job:lambda:None)
   exporter=GameAssetExports(imports);exporter._state=lambda *args,**kwargs:state
   job={'include_images':False,'actor_id':1,'project':{'id':'owned'},'source_import_id':'owned'}
   directory=folder/'snapshot';directory.mkdir();snapshot=exporter._capture(job,work,{},directory)
   replacement=(directory/snapshot['replacements']['documents'][item['document_path']]['path']).read_bytes()
   self.assertEqual(replacement,fmt.render(doc,changes,fcfg))
   result=workspace.export_workspace(work.root,folder/'out',assets,formats,document_replacements={item['document_path']:replacement},reserve_bytes=0)
   self.assertEqual((result.root/src.name).read_bytes(),replacement)

if __name__=='__main__':unittest.main(verbosity=2)
