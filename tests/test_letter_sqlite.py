"""Synthetic SQLite fixtures; no game data or external paths."""
from pathlib import Path
from dataclasses import replace
from collections.abc import Mapping
import importlib.util,sys,sqlite3,unittest,tempfile
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import url2pathname
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'src'),str(root)]
from plugins.vn_letter_sqlite import format as m
from scriptneko.sdk import FormatError
CFG={'variant':m.VARIANT,'dataset':'ui','column':'en'}
def fixture(trigger=False,view=False):
 db=sqlite3.connect(':memory:');db.execute(m.DDL['ui']);db.executemany('INSERT INTO localized_texts VALUES (?,?,?,?,?)',[("token' OR 1=1 --",'Owned source','a','b','c'),('second','Another source','z','y','x'),('control','Do [not] touch','1','2','3')]);db.commit()
 if trigger:db.execute('CREATE TRIGGER danger AFTER UPDATE ON localized_texts BEGIN DELETE FROM localized_texts; END');db.commit()
 if view:db.execute('CREATE VIEW danger AS SELECT * FROM localized_texts');db.commit()
 data=db.serialize();db.close();return data
class Tests(unittest.TestCase):
 def setUp(self):self.f=m.LetterSQLiteFormat();self.raw=fixture()
 def test_noop_and_parameterized_hostile_literals(self):
  d=self.f.parse(self.raw,CFG);self.assertEqual(len(d.units),2);self.assertEqual(self.f.render(d,{},CFG),self.raw);self.assertEqual(self.f.render(d,{d.units[0].key:d.units[0].source},CFG),self.raw)
  row=next(x for x in d.units if x.source=='Owned source');target="x'); DROP TABLE anything;--";changed=self.f.render(d,{row.key:target},CFG)
  db=sqlite3.connect(':memory:');db.deserialize(changed);self.assertEqual(db.execute('PRAGMA quick_check').fetchone(),('ok',));rows=db.execute('SELECT rowid,* FROM localized_texts ORDER BY TOKEN').fetchall();db.close()
  db=sqlite3.connect(':memory:');db.deserialize(self.raw);before=db.execute('SELECT rowid,* FROM localized_texts ORDER BY TOKEN').fetchall();db.close()
  expected=[tuple(target if j==2 and i=="token' OR 1=1 --" else v for j,v in enumerate(x)) for x in before for i in (x[1],)]
  self.assertEqual(rows,expected);self.assertEqual(len(rows),3)
 def test_trigger_view_and_malformed_refuse(self):
  for raw in (fixture(trigger=True),fixture(view=True),self.raw[:100],b'not sqlite',self.raw+b'X'*(m.MAX_BYTES+1)):
   with self.subTest(n=len(raw)),self.assertRaises(FormatError):self.f.parse(raw,CFG)
 def test_unknown_config_and_control_refuse(self):
  d=self.f.parse(self.raw,CFG)
  for cfg in (dict(CFG,column='drop'),dict(CFG,dataset='story'),dict(CFG,variant='other')):
   with self.assertRaises(FormatError):self.f.parse(self.raw,cfg)
  for targets in ({'bogus':'owned'},{d.units[0].key:'hello [x]'},{d.units[0].key:1},{d.units[0].key:''}):
   with self.assertRaises(FormatError):self.f.render(d,targets,CFG)
 def test_snapshot_mutation_from_callback_refused(self):
  d=self.f.parse(self.raw,CFG)
  class Evil(Mapping):
   def __len__(self):return 1
   def __iter__(self):return iter((d.units[0].key,))
   def __getitem__(self,k):object.__setattr__(d,'units',());return 'edited'
  with self.assertRaises(FormatError):self.f.render(d,Evil(),CFG)
 def test_temporary_storage_space_failures_and_cleanup(self):
  with tempfile.TemporaryDirectory(prefix='owned-sql-safety-') as temp:
   with patch.object(m.tempfile,'tempdir',temp),patch.object(m.shutil,'disk_usage',return_value=SimpleNamespace(free=0)):
    with self.assertRaises(FormatError):self.f.parse(self.raw,CFG)
   self.assertEqual(list(Path(temp).iterdir()),[])
   with patch.object(m.tempfile,'tempdir',temp),patch.object(m.os,'fsync',side_effect=OSError('synthetic disk failure')):
    with self.assertRaises(FormatError):self.f.parse(self.raw,CFG)
   self.assertEqual(list(Path(temp).iterdir()),[])
 def test_cancellation_during_copy_and_backup_cleans_temporary_file(self):
  class Cancel:
   def __init__(self,limit):self.n=0;self.limit=limit
   def check(self):
    self.n+=1
    if self.n>=self.limit:raise InterruptedError('synthetic cancellation')
  with tempfile.TemporaryDirectory(prefix='owned-sql-cancel-') as temp:
   for limit in (2,4):
    with self.subTest(limit=limit),patch.object(m.tempfile,'tempdir',temp):
     with self.assertRaises(InterruptedError):m.LetterSQLiteFormat(Cancel(limit)).parse(self.raw,CFG)
    self.assertEqual(list(Path(temp).iterdir()),[])
 def test_extra_schema_objects_are_rejected(self):
  db=sqlite3.connect(':memory:');db.execute(m.DDL['ui']);db.execute('CREATE TABLE extra1(x)');db.execute('CREATE TABLE extra2(x)');db.commit();raw=db.serialize();db.close()
  with self.assertRaises(FormatError):self.f.parse(raw,CFG)
 def test_substitution_before_sqlite_open_rejected(self):
  original_connect=sqlite3.connect;db=original_connect(':memory:');db.execute(m.DDL['ui']);db.execute('INSERT INTO localized_texts VALUES (?,?,?,?,?)',('injected','Injected','a','b','c'));db.commit();other=db.serialize();db.close();events=[]
  def connect(value,*args,**kwargs):
   if type(value) is str and value.startswith('file:') and kwargs.get('uri'):
    path=Path(url2pathname(urlsplit(value).path)).resolve();path.write_bytes(other);events.append('replaced')
   return original_connect(value,*args,**kwargs)
  with patch.object(m.sqlite3,'connect',side_effect=connect):
   with self.assertRaises(FormatError):self.f.parse(self.raw,CFG)
  self.assertEqual(events,['replaced'])
 def test_mutation_and_restoration_during_backup_cannot_taint_document(self):
  original_connect=sqlite3.connect;db=original_connect(':memory:');db.execute(m.DDL['ui']);db.execute('INSERT INTO localized_texts VALUES (?,?,?,?,?)',('injected','Injected','a','b','c'));db.commit();other=db.serialize();db.close();events=[]
  class Proxy:
   def __init__(self,inner,path):self.inner=inner;self.path=path
   def __getattr__(self,name):return getattr(self.inner,name)
   def backup(self,dst,**kwargs):
    self.path.write_bytes(other);events.append('mutated')
    try:return self.inner.backup(dst,**kwargs)
    finally:self.path.write_bytes(self_raw);events.append('restored')
  self_raw=self.raw
  def connect(value,*args,**kwargs):
   inner=original_connect(value,*args,**kwargs)
   if type(value) is str and value.startswith('file:') and kwargs.get('uri'):
    return Proxy(inner,Path(url2pathname(urlsplit(value).path)).resolve())
   return inner
  with patch.object(m.sqlite3,'connect',side_effect=connect):
   try:
    doc=self.f.parse(self.raw,CFG)
    self.assertEqual({u.source for u in doc.units},{'Owned source','Another source'})
   except FormatError:pass
  self.assertEqual(events,['mutated','restored'])
 def test_wal_and_forged_page_count_are_rejected(self):
  for data in (self.raw[:18]+bytes((2,2))+self.raw[20:],self.raw[:28]+(0x7fffffff).to_bytes(4,'big')+self.raw[32:],self.raw[:16]+(8192).to_bytes(2,'big')+self.raw[18:]):
   with self.assertRaises(FormatError):self.f.parse(data,CFG)
 def test_extension_disable_failure_closes_connections_and_cleans_copy(self):
  original_connect=sqlite3.connect
  for phase in ('memory','disk'):
   events=[]
   class Proxy:
    def __init__(self,inner):self.inner=inner
    def __getattr__(self,name):return getattr(self.inner,name)
    def enable_load_extension(self,value):raise sqlite3.OperationalError('owned failure')
    def close(self):events.append('closed');return self.inner.close()
   def connect(value,*args,**kwargs):
    inner=original_connect(value,*args,**kwargs)
    if (phase=='memory' and value==':memory:') or (phase=='disk' and type(value) is str and value.startswith('file:')):return Proxy(inner)
    return inner
   with tempfile.TemporaryDirectory(prefix='owned-sql-disable-') as tmp:
    with patch.object(m.tempfile,'tempdir',tmp),patch.object(m.sqlite3,'connect',side_effect=connect):
     with self.assertRaises(FormatError):self.f.parse(self.raw,CFG)
    self.assertEqual(events,['closed']);self.assertEqual(list(Path(tmp).iterdir()),[])
 def test_forged_snapshot_and_cancellation_refused(self):
  d=self.f.parse(self.raw,CFG)
  with self.assertRaises(FormatError):self.f.render(replace(d,units=()),{},CFG)
  class Cancel:
   def check(self):raise InterruptedError('stopped')
  with self.assertRaises(InterruptedError):m.LetterSQLiteFormat(Cancel()).parse(self.raw,CFG)
if __name__=='__main__':unittest.main()
