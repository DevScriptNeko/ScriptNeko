# SPDX-License-Identifier: GPL-3.0-only
"""Research-only subprocess-backed large editable RPYC format."""
from collections.abc import Mapping
from dataclasses import dataclass,asdict
from hashlib import sha256
from pathlib import Path
import base64,json,os,subprocess,sys,time,importlib.util
from . import large_process_group as group
import scriptneko.sdk as sdk
from scriptneko.sdk import Cancellation,Diagnostic,Document,FormatError,Unit
from .compiled_editable import targets
MAX_RAW=64*1024**2;MAX_WIRE=100*1024**2;MAX_UNITS=100000;MAX_CHARS=64*1024**2;MAX_WALL_SECONDS=300
VARIANT='rpyc-7.4.4.1439-large-isolated-v1';FORMAT='vn_renpy_container:rpyc-large-isolated'
GILDED_VARIANT='rpyc-8.0.3.22090809-large-isolated-v1'
VARIANT_V2='rpyc-7.4.4.1439-large-isolated-menu-selfref-v2'
def fail(code,message):raise FormatError(code,message)
def encode_projection(units,diagnostics):
 return {'units':[asdict(u) for u in units],'diagnostics':[asdict(d) for d in diagnostics]}
def bounded_json(value,limit,*,sort_keys=False,collect=True):
 encoder=json.JSONEncoder(ensure_ascii=True,sort_keys=sort_keys,separators=(',',':'));h=sha256();parts=[];size=0
 try:
  for part in encoder.iterencode(value):
   piece=part.encode('ascii');size+=len(piece)
   if size>limit:fail('limit','Encoded worker data exceeds its budget')
   if collect:parts.append(piece)
   else:h.update(piece)
 except FormatError:raise
 except (TypeError,ValueError,UnicodeError):fail('text','Worker data is not JSON serializable')
 return b''.join(parts) if collect else h.hexdigest()
def fingerprint(projection):return bounded_json(projection,MAX_WIRE,sort_keys=True,collect=False)
def validate_snapshot_projection(document):
 if type(document.units) is not tuple or type(document.diagnostics) is not tuple or len(document.units)>MAX_UNITS or len(document.diagnostics)>MAX_UNITS:fail('snapshot','Invalid isolated projection')
 seen=set();characters=0
 for u in document.units:
  if type(u) is not Unit or type(u.key) is not str or not 1<=len(u.key)<=256 or u.key in seen or type(u.source) is not str or len(u.source)>1000000 or u.target is not None or u.speaker is not None and (type(u.speaker) is not str or len(u.speaker)>1000000) or type(u.gender) is not str or len(u.gender)>32 or type(u.order) is not int or not 0<=u.order<2100000:fail('snapshot','Invalid isolated unit')
  seen.add(u.key);characters+=len(u.source)+len(u.speaker or '')
  if characters>MAX_CHARS:fail('limit','Projection exceeds text budget')
 for d in document.diagnostics:
  if type(d) is not Diagnostic or any(type(v) is not str or len(v)>1000000 for v in (d.code,d.message,d.location,d.severity)):fail('snapshot','Invalid isolated diagnostic')
  characters+=sum(len(v) for v in (d.code,d.message,d.location,d.severity))
  if characters>MAX_CHARS:fail('limit','Projection exceeds text budget')
 return encode_projection(document.units,document.diagnostics)
@dataclass(frozen=True,slots=True)
class Snapshot:
 source_digest:str
 projection_digest:str
 variant:str
class LargeCandidate:
 api_version=1;format_id=FORMAT;version='1.0.0'
 def __init__(self,cancellation=None):self.cancellation=cancellation or Cancellation()
 def validate_config(self,config):
  self._capture_config(config)
 def _capture_config(self,config):
  try:
   if not isinstance(config,Mapping) or len(config)!=1:fail('config','Select the explicit isolated large RPYC format')
   captured={}
   for ordinal,pair in enumerate(config.items()):
    if ordinal or type(pair) not in (tuple,list) or len(pair)!=2 or pair[0]!='variant' or type(pair[1]) is not str or pair[1] not in (VARIANT,VARIANT_V2,GILDED_VARIANT):fail('config','Invalid isolated format configuration')
    captured[pair[0]]=pair[1]
   if len(captured)!=1 or len(config)!=1:fail('config','Isolated format configuration changed')
   return captured['variant']
  except (AttributeError,KeyError,TypeError,ValueError,OverflowError) as exc:
   if isinstance(exc,FormatError):raise
   raise FormatError('config','Invalid isolated format configuration') from exc
 def _with_cancellation(self,cancellation):
  if callable(getattr(cancellation,'check',None)):return type(self)(cancellation)
  if callable(cancellation):return type(self)(Cancellation(cancellation))
  fail('contract','Cancellation must be a checker or predicate')
 def parse_with_cancellation(self,raw,config,cancellation):
  return self._with_cancellation(cancellation).parse(raw,config)
 def render_with_cancellation(self,document,translations,config,cancellation):
  return self._with_cancellation(cancellation).render(document,translations,config)
 def _run(self,request):
  self.cancellation.check();wire=bounded_json(request,MAX_WIRE)
  plugin=Path(__file__).resolve().parent;worker=plugin/'large_rpyc_worker.py';src=Path(sdk.__file__).resolve().parents[2];deadline=time.monotonic()+MAX_WALL_SECONDS
  try:
   tree=group.launch([sys.executable,'-I',str(worker),str(src),str(plugin)],3*1024**3,240);proc=tree.process
  except (OSError,group.ProcessGroupError):fail('worker','Isolated worker or its hard process-tree limits could not start')
  try:
   first=wire
   while True:
    self.cancellation.check();remaining=deadline-time.monotonic()
    if remaining<=0:fail('timeout','Isolated worker exceeded its time limit')
    try:out,err=proc.communicate(input=first,timeout=min(1,remaining));break
    except subprocess.TimeoutExpired:first=None
   if proc.returncode or len(out)>MAX_WIRE:fail('worker','Isolated worker failed or exceeded a resource limit')
   try:response=json.loads(out)
   except (ValueError,UnicodeError):fail('worker','Isolated worker returned invalid data')
   if type(response) is not dict or response.get('ok') is not True:fail('worker', 'Isolated worker refused input or resource limits')
   return response
  finally:
   tree.close()
 def parse(self,raw,config):
  variant=self._capture_config(config)
  if type(raw) is not bytes or not 1<=len(raw)<=MAX_RAW:fail('limit','Invalid bounded RPYC bytes')
  response=self._run({'op':'parse','variant':variant,'raw':base64.b64encode(raw).decode('ascii')});p=response.get('projection')
  if type(p) is not dict or set(p)!={'units','diagnostics'} or type(p['units']) is not list or type(p['diagnostics']) is not list or len(p['units'])>MAX_UNITS or len(p['diagnostics'])>MAX_UNITS:fail('worker','Invalid worker projection')
  units=[];seen=set();characters=0
  for u in p['units']:
   if type(u) is not dict or set(u)!={'key','source','target','speaker','gender','order'} or type(u['key']) is not str or not 1<=len(u['key'])<=256 or u['key'] in seen or type(u['source']) is not str or len(u['source'])>1000000 or u['target'] is not None or u['speaker'] is not None and (type(u['speaker']) is not str or len(u['speaker'])>1000000) or type(u['gender']) is not str or len(u['gender'])>32 or type(u['order']) is not int or not 0<=u['order']<2100000:fail('worker','Invalid worker unit')
   characters+=len(u['source'])+len(u['speaker'] or '');seen.add(u['key']);units.append(Unit(**u))
  diagnostics=[]
  for d in p['diagnostics']:
   if type(d) is not dict or set(d)!={'code','message','location','severity'} or any(type(v) is not str or len(v)>1000000 for v in d.values()):fail('worker','Invalid worker diagnostic')
   characters+=sum(len(v) for v in d.values());diagnostics.append(Diagnostic(**d))
  if characters>MAX_CHARS:fail('limit','Worker projection exceeds text budget')
  digest=fingerprint(p)
  if response.get('projection_sha256')!=digest:fail('worker','Worker projection digest mismatch')
  return Document(FORMAT,raw,tuple(units),Snapshot(sha256(raw).hexdigest(),digest,variant),tuple(diagnostics))
 def render(self,document,translations,config):
  variant=self._capture_config(config)
  if type(document) is not Document or document.format_id!=FORMAT or type(document.raw) is not bytes or not 1<=len(document.raw)<=MAX_RAW or type(document.state) is not Snapshot or document.state.variant!=variant or document.state.source_digest!=sha256(document.raw).hexdigest():fail('snapshot','Invalid isolated document snapshot')
  if document.api_version!=1 or type(document.api_version) is not int:fail('snapshot','Invalid isolated API version')
  projection=validate_snapshot_projection(document)
  if fingerprint(projection)!=document.state.projection_digest:fail('snapshot','Isolated projection was modified')
  values=targets(translations,{u.key for u in document.units});response=self._run({'op':'render','variant':variant,'raw':base64.b64encode(document.raw).decode('ascii'),'projection':document.state.projection_digest,'translations':values})
  try:data=base64.b64decode(response['data'],validate=True)
  except Exception:fail('worker','Invalid isolated output')
  if not 1<=len(data)<=MAX_RAW:fail('worker','Invalid isolated output length')
  return data
