# SPDX-License-Identifier: GPL-3.0-only
"""Bounded in-memory editor of one exact, simple SQLite table; no paths."""
from dataclasses import dataclass
from collections.abc import Mapping
from hashlib import sha256
import sqlite3,unicodedata,re,os,shutil,tempfile
from scriptneko.sdk import Cancellation,Document,FormatError,Unit

FORMAT='vn_letter_sqlite:rows'
VARIANT='letter-sqlite-localized-v1'
MAX_BYTES=16*1024*1024
MAX_ROWS=50000
MAX_FIELD=65536
MAX_TOTAL=24*1024*1024
URL=re.compile(r'(?i)(?:https?://|www\.)')
DDL={
 'ui':"CREATE TABLE localized_texts (TOKEN Text NOT NULL PRIMARY KEY , 'en' TEXT, 'cn' TEXT, 'ru' TEXT, 'zh' TEXT)",
 'story':"CREATE TABLE localized_texts (TOKEN Text NOT NULL PRIMARY KEY , 'ZH' TEXT, 'RU' TEXT, 'CN' TEXT)"}
COLUMNS={'ui':('TOKEN','en','cn','ru','zh'),'story':('TOKEN','ZH','RU','CN')}
READ={'ui':'SELECT rowid, TOKEN, "en", "cn", "ru", "zh" FROM localized_texts ORDER BY TOKEN',
      'story':'SELECT rowid, TOKEN, "ZH", "RU", "CN" FROM localized_texts ORDER BY TOKEN'}
WRITE={'en':'UPDATE localized_texts SET "en"=? WHERE TOKEN=?', 'cn':'UPDATE localized_texts SET "cn"=? WHERE TOKEN=?',
       'ru':'UPDATE localized_texts SET "ru"=? WHERE TOKEN=?','zh':'UPDATE localized_texts SET "zh"=? WHERE TOKEN=?',
       'ZH':'UPDATE localized_texts SET "ZH"=? WHERE TOKEN=?','RU':'UPDATE localized_texts SET "RU"=? WHERE TOKEN=?',
       'CN':'UPDATE localized_texts SET "CN"=? WHERE TOKEN=?'}

def fail(code,msg):raise FormatError(code,msg)
def plain(v):
 return (type(v) is str and 0<len(v)<=MAX_FIELD and bool(v.strip()) and URL.search(v) is None
         and not any(c in v for c in '[]{}%$@#|^~_\\<>')
         and not any(unicodedata.category(c) in ('Cc','Cf','Cs','Zl','Zp') for c in v))
def config(x,*,variant=VARIANT):
 if type(x) is not dict or len(x)!=3 or set(x)!={'variant','dataset','column'} or any(type(k) is not str or type(v) is not str for k,v in x.items()):fail('config','Exact configuration required')
 if x['variant']!=variant or x['dataset'] not in COLUMNS or x['column'] not in COLUMNS[x['dataset']][1:]:fail('config','Unknown dataset or column')
 return dict(x)
@dataclass(frozen=True)
class Snapshot:
 dataset:str
 column:str
 digest:str
 entries:tuple

def open_db(raw,cancel):
 if type(raw) is not bytes or not 100<=len(raw)<=MAX_BYTES or not raw.startswith(b'SQLite format 3\x00'):fail('limit','Expected bounded SQLite bytes')
 # Only the observed rollback-journal, fixed-page, self-contained databases.
 page_size=int.from_bytes(raw[16:18],'big');declared_pages=int.from_bytes(raw[28:32],'big')
 if raw[18:20]!=b'\x01\x01' or page_size!=4096 or not 1<=declared_pages<=MAX_BYTES//4096 or declared_pages*4096!=len(raw):fail('limit','Unsupported SQLite page layout or WAL')
 cancel.check();db=sqlite3.connect(':memory:')
 try:
  db.enable_load_extension(False)
  if hasattr(db,'setconfig'):
   if hasattr(sqlite3,'SQLITE_DBCONFIG_DEFENSIVE'):db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE,True)
   if hasattr(sqlite3,'SQLITE_DBCONFIG_TRUSTED_SCHEMA'):db.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA,False)
  # Stage untrusted bytes in a private bounded file and use SQLite's regular
  # read-only file path; CPython's deserialize API does not provide the extra
  # input padding recommended by SQLite for potentially hostile databases.
  temp_root=tempfile.gettempdir()
  if shutil.disk_usage(temp_root).free < len(raw)+32*1024*1024:
   fail('storage','Insufficient temporary space for SQLite validation')
  db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA temp_store=MEMORY')
  with tempfile.TemporaryDirectory(prefix='scriptneko-sql-') as temp:
   if os.name != 'nt' and os.stat(temp).st_mode & 0o077:
    fail('storage','Temporary SQLite directory is not private')
   from pathlib import Path
   path=Path(temp)/'source.sqlite';flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)
   descriptor=os.open(path,flags,0o600)
   with os.fdopen(descriptor,'wb') as output:
    for offset in range(0,len(raw),65536):
     cancel.check();part=raw[offset:offset+65536]
     if output.write(part)!=len(part):fail('storage','Temporary SQLite write incomplete')
    output.flush();os.fsync(output.fileno())
   cancel.check()
   disk=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
   try:
    disk.enable_load_extension(False)
    if hasattr(disk,'setconfig'):
     if hasattr(sqlite3,'SQLITE_DBCONFIG_DEFENSIVE'):disk.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE,True)
     if hasattr(sqlite3,'SQLITE_DBCONFIG_TRUSTED_SCHEMA'):disk.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA,False)
    disk.execute('PRAGMA trusted_schema=OFF');disk.execute('PRAGMA query_only=ON');checks=[0]
    if disk.execute('PRAGMA page_size').fetchone()!=(4096,) or disk.execute('PRAGMA page_count').fetchone()!=(declared_pages,):fail('limit','SQLite page count differs from validated header')
    def backup_progress(status,remaining,total):
     cancel.check();checks[0]+=1
     if checks[0]>10000 or total!=declared_pages or remaining<0 or remaining>total:fail('limit','SQLite backup exceeded page or progress bounds')
    disk.backup(db,pages=128,progress=backup_progress)
    cancel.check()
    # The in-memory database must be the exact bytes supplied by the caller.
    # This detects substitution or persistent mutation of the staged file.
    if db.serialize()!=raw:fail('conflict','Temporary SQLite snapshot differs from input')
   finally:disk.close()
  db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA query_only=ON')
  cancelled=[];steps=[0]
  def progress():
   steps[0]+=1
   try:cancel.check()
   except BaseException as e:cancelled.append(e);return 1
   return int(steps[0]>200000)
  db.set_progress_handler(progress,1000)
  return db,cancelled
 except InterruptedError:
  db.close();raise
 except OSError as error:
  db.close();raise FormatError('storage','Private SQLite staging failed') from error
 except Exception:
  db.close();raise

def scan(db,dataset,cancel):
 cancel.check();objects=sorted(db.execute('SELECT type,name,tbl_name,rootpage,sql FROM sqlite_schema LIMIT 3').fetchall())
 if len(objects)!=2 or (objects[0][0:3],objects[0][4])!=(('index','sqlite_autoindex_localized_texts_1','localized_texts'),None) or (objects[1][0:3],objects[1][4])!=(('table','localized_texts','localized_texts'),DDL[dataset]) or any(type(o[3]) is not int or o[3]<1 for o in objects):fail('schema','Database contains unsupported schema objects')
 info=db.execute('PRAGMA table_info(localized_texts)').fetchall()
 if tuple(x[1] for x in info)!=COLUMNS[dataset] or len(info)!=len(COLUMNS[dataset]):fail('schema','Database columns differ')
 if not (info[0][3]==1 and info[0][5]==1 and all(x[5]==0 for x in info[1:])):fail('schema','Database primary key differs')
 meta=tuple(db.execute('PRAGMA '+p).fetchone()[0] for p in ('encoding','page_size','user_version','application_id','auto_vacuum','schema_version'))
 if meta!=('UTF-8',4096,0,0,0,1):fail('schema','Database storage options differ')
 if db.execute('PRAGMA quick_check').fetchone()!=('ok',):fail('integrity','SQLite integrity check failed')
 rows=[];total=0
 for row in db.execute(READ[dataset]):
  if len(rows)%256==0:cancel.check()
  if len(rows)>=MAX_ROWS or len(row)!=len(COLUMNS[dataset])+1:fail('limit','SQLite rows exceed bound')
  if type(row[0]) is not int or any(type(v) is not str or len(v)>MAX_FIELD for v in row[1:]):fail('schema','Rows must contain an integer rowid and bounded TEXT')
  total+=sum(len(v) for v in row[1:])
  if total>MAX_TOTAL:fail('limit','SQLite text exceeds bound')
  rows.append(tuple(row))
 return tuple(rows),(tuple(objects),meta)

def capture(doc,*,format_id=FORMAT):
 if type(doc) is not Document or type(doc.format_id) is not str or doc.format_id!=format_id or type(doc.raw) is not bytes or len(doc.raw)>MAX_BYTES or type(doc.api_version) is not int or doc.api_version!=1 or type(doc.diagnostics) is not tuple or doc.diagnostics or type(doc.units) is not tuple or len(doc.units)>MAX_ROWS or type(doc.state) is not Snapshot:fail('snapshot','Expected bounded exact SQLite snapshot')
 st=doc.state
 if type(st.dataset) is not str or st.dataset not in COLUMNS or type(st.column) is not str or st.column not in COLUMNS[st.dataset][1:] or type(st.digest) is not str or len(st.digest)!=64 or any(c not in '0123456789abcdef' for c in st.digest) or type(st.entries) is not tuple or len(st.entries)!=len(doc.units):fail('snapshot','Invalid SQLite snapshot')
 units=[];entries=[]
 for i,(u,e) in enumerate(zip(doc.units,st.entries,strict=True)):
  if type(u) is not Unit or type(u.key) is not str or len(u.key)!=70 or not u.key.startswith('entry-') or type(u.source) is not str or len(u.source)>MAX_FIELD or u.target is not None or u.speaker is not None or type(u.gender) is not str or u.gender!='unknown' or type(u.order) is not int or u.order!=i or type(e) is not tuple or len(e)!=2 or type(e[0]) is not str or type(e[1]) is not str or e[0]!=u.key or len(e[1])>MAX_FIELD:fail('snapshot','Invalid SQLite unit')
  units.append(Unit(u.key,u.source,None,None,'unknown',i));entries.append((e[0],e[1]))
 return Document(format_id,doc.raw,tuple(units),Snapshot(st.dataset,st.column,st.digest,tuple(entries)),(),1)

def same(a,b):return a.format_id==b.format_id and a.raw==b.raw and a.units==b.units and a.state==b.state and a.diagnostics==b.diagnostics and a.api_version==b.api_version

def call_error(e,cancelled):
 if cancelled:raise cancelled[0]
 if isinstance(e,FormatError):raise e
 raise FormatError('sqlite','SQLite input failed bounded validation') from e

class LetterSQLiteFormat:
 api_version=1;version='1.0.0';format_id=FORMAT
 variant=VARIANT
 def __init__(self,cancellation=None):self.cancellation=cancellation if cancellation is not None else Cancellation()
 def _config(self,value):return config(value,variant=self.variant)
 def _capture(self,document):return capture(document,format_id=self.format_id)
 def admits_source(self,value):return plain(value)
 def valid_target(self,source,value):return plain(value)
 def validate_config(self,value):self._config(value)
 def validate_native_replacement(self,candidate,canonical,value):
  """Require exact logical DB equivalence before the host publishes canonical bytes."""
  cfg=self._config(value)
  if type(candidate) is not bytes or type(canonical) is not bytes or len(candidate)>MAX_BYTES or len(canonical)>MAX_BYTES:
   fail('limit','SQLite replacement exceeds the byte bound')
  if candidate==canonical:return
  left=right=None;left_cancelled=[];right_cancelled=[]
  try:
   left,left_cancelled=open_db(candidate,self.cancellation)
   right,right_cancelled=open_db(canonical,self.cancellation)
   rows_left,metadata_left=scan(left,cfg['dataset'],self.cancellation)
   rows_right,metadata_right=scan(right,cfg['dataset'],self.cancellation)
   if metadata_left!=metadata_right or rows_left!=rows_right:
    fail('document_integrity','SQLite replacement changed schema, row identities or unselected values')
  except (sqlite3.Error,UnicodeError,FormatError) as error:
   call_error(error,left_cancelled or right_cancelled)
  finally:
   if left is not None:left.close()
   if right is not None:right.close()
 def parse(self,raw,value):
  cfg=self._config(value);cancelled=[];db=None
  try:
   db,cancelled=open_db(raw,self.cancellation);rows,_=scan(db,cfg['dataset'],self.cancellation);at=COLUMNS[cfg['dataset']].index(cfg['column'])+1;units=[];entries=[]
   for row in rows:
    if len(units)%256==0:self.cancellation.check()
    token,val=row[1],row[at]
    if not self.admits_source(val):continue
    key='entry-'+sha256(token.encode('utf8','strict')).hexdigest();units.append(Unit(key,val,order=len(units)));entries.append((key,token))
   if len(set(x[0] for x in entries))!=len(entries):fail('schema','SQLite keys are not unique')
   return Document(self.format_id,raw,tuple(units),Snapshot(cfg['dataset'],cfg['column'],sha256(raw).hexdigest(),tuple(entries)))
  except (sqlite3.Error,UnicodeError,FormatError) as e:call_error(e,cancelled)
  finally:
   if db is not None:db.close()
 def render(self,document,translations,value):
  private=self._capture(document);cfg=self._config(value)
  if not isinstance(translations,Mapping):fail('mapping','Targets require a bounded mapping')
  try:
   targets={}
   for k,v in translations.items():
    if type(k) is not str or k in targets or len(targets)>=MAX_ROWS:fail('mapping','Invalid target key')
    targets[k]=v
  except FormatError:raise
  except Exception as e:raise FormatError('mapping','Cannot capture targets') from e
  if not same(self._capture(document),private):fail('snapshot','SQLite snapshot changed')
  baseline=self.parse(private.raw,cfg)
  if not same(private,baseline):fail('snapshot','SQLite snapshot differs from source')
  known={u.key:u.source for u in baseline.units};lookup=dict(baseline.state.entries);total=0
  for k,v in targets.items():
   if k not in known or not self.valid_target(known[k],v):fail('mapping','Unknown key or unsafe target')
   total+=len(v.encode('utf8','strict'))
   if total>MAX_TOTAL:fail('limit','Target text exceeds bound')
  updates={lookup[k]:v for k,v in targets.items() if v!=known[k]}
  if not updates:
   if not same(self._capture(document),private):fail('snapshot','SQLite snapshot changed')
   return private.raw
  db=None;cancelled=[]
  try:
   db,cancelled=open_db(private.raw,self.cancellation);before,meta=scan(db,cfg['dataset'],self.cancellation);db.execute('PRAGMA query_only=OFF');at=COLUMNS[cfg['dataset']].index(cfg['column'])+1
   for n,(token,val) in enumerate(updates.items()):
    if n%256==0:self.cancellation.check()
    cur=db.execute(WRITE[cfg['column']],(val,token))
    if cur.rowcount!=1:fail('sqlite','Update did not address exactly one row')
   db.commit();db.execute('PRAGMA query_only=ON');after,post_meta=scan(db,cfg['dataset'],self.cancellation)
   if meta!=post_meta or len(before)!=len(after):fail('sqlite','Database schema or row count changed')
   for a,b in zip(before,after,strict=True):
    expected=list(a)
    if a[1] in updates:expected[at]=updates[a[1]]
    if tuple(expected)!=b:fail('sqlite','Unexpected database field change')
   out=db.serialize();self.cancellation.check()
   if type(out) is not bytes or len(out)>MAX_BYTES:fail('limit','Edited SQLite exceeds byte bound')
   db.close();db=None
   verify,cancelled2=open_db(out,self.cancellation);cancelled=cancelled2
   try:
    final,final_meta=scan(verify,cfg['dataset'],self.cancellation)
    if final!=after or final_meta!=meta:fail('sqlite','Serialized SQLite failed full verification')
   finally:verify.close()
   fresh=self.parse(out,cfg)
   if [(u.key,u.source) for u in fresh.units]!=[(u.key,targets.get(u.key,u.source)) for u in baseline.units]:fail('sqlite','Editable projection changed')
   if not same(self._capture(document),private):fail('snapshot','SQLite snapshot changed')
   return out
  except (sqlite3.Error,UnicodeError,FormatError) as e:call_error(e,cancelled)
  finally:
   if db is not None:db.close()
