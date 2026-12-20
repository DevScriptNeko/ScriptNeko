# SPDX-License-Identifier: GPL-3.0-only
"""Conservative single-file text map adapter, experimental."""
from dataclasses import dataclass
from hashlib import sha256
import re
from scriptneko.sdk import Cancellation, Document, FormatError, Unit
from . import binary

FORMAT='vn_nosleep_msgpack:text'
VARIANT='nosleep-msgpack-lz4-string-map-v1'
LINES_VARIANT='nosleep-msgpack-lz4-string-map-lines-v1'
MAX_ROWS=10000

def config(value):
 if type(value) is not dict or len(value)!=1 or any(type(k) is not str or type(v) is not str for k,v in value.items()) or value.get('variant') not in (VARIANT,LINES_VARIANT):raise FormatError('config','Exact variant required')
 return {'variant':value['variant']}

def acceptable(value,allow_lines=False):
 return binary.plain(value,allow_lines) and 'http://' not in value.lower() and 'https://' not in value.lower() and 'www.' not in value.lower()

@dataclass(frozen=True)
class Snapshot:
 digest:str
 entries:tuple

def capture(document):
 if type(document) is not Document or type(document.format_id) is not str or document.format_id!=FORMAT or type(document.raw) is not bytes or len(document.raw)>binary.LIMIT or type(document.api_version) is not int or document.api_version!=1 or type(document.diagnostics) is not tuple or document.diagnostics or type(document.units) is not tuple or len(document.units)>MAX_ROWS or type(document.state) is not Snapshot:raise FormatError('snapshot','Expected bounded exact snapshot')
 state=document.state
 if type(state.digest) is not str or len(state.digest)!=64 or any(c not in '0123456789abcdef' for c in state.digest) or type(state.entries) is not tuple or len(state.entries)!=len(document.units):raise FormatError('snapshot','Invalid snapshot state')
 entries=[];units=[]
 for i,(unit,entry) in enumerate(zip(document.units,state.entries,strict=True)):
  if type(unit) is not Unit or type(unit.key) is not str or len(unit.key)!=70 or not unit.key.startswith('entry-') or type(unit.source) is not str or len(unit.source)>4096 or unit.target is not None or unit.speaker is not None or type(unit.gender) is not str or unit.gender!='unknown' or type(unit.order) is not int or unit.order!=i or type(entry) is not tuple or len(entry)!=2 or type(entry[0]) is not str or entry[0]!=unit.key or type(entry[1]) is not str or len(entry[1])>65536:raise FormatError('snapshot','Invalid snapshot entry')
  entries.append((entry[0],entry[1]));units.append(Unit(unit.key,unit.source,order=i))
 return Document(FORMAT,document.raw,tuple(units),Snapshot(state.digest,tuple(entries)),(),1)

def same(a,b):return a.format_id==b.format_id and a.raw==b.raw and a.units==b.units and a.state==b.state and a.diagnostics==b.diagnostics and a.api_version==b.api_version

class NoSleepTextFormat:
 api_version=1;version='0.1.0';format_id=FORMAT
 def __init__(self,cancellation=None):self.cancellation=cancellation if cancellation is not None else Cancellation()
 def validate_config(self,value):config(value)
 def parse(self,raw,value):
  cfg=config(value);allow_lines=cfg['variant']==LINES_VARIANT;self.cancellation.check()
  try:
   rows=binary.read_map(binary.unpack(raw));units=[];entries=[]
   for key,text,_,_ in rows:
    if len(units)%256==0:self.cancellation.check()
    if re.fullmatch(r'[0-9]{3}_[0-9]{3}',key) is None or not acceptable(text,allow_lines):continue
    unit_key='entry-'+sha256(key.encode('utf8','strict')).hexdigest()
    units.append(Unit(unit_key,text,order=len(units)));entries.append((unit_key,key))
   if len({x[0] for x in entries})!=len(entries):raise FormatError('format','Duplicate keys')
   self.cancellation.check()
   return Document(FORMAT,raw,tuple(units),Snapshot(sha256(raw).hexdigest(),tuple(entries)))
  except (binary.Refused,UnicodeError) as exc:raise FormatError('format','Unsupported or malformed MessagePack text') from exc
 def render(self,document,translations,value):
  cfg=config(value);allow_lines=cfg['variant']==LINES_VARIANT;original=capture(document);self.cancellation.check()
  if type(translations) is not dict or len(translations)>MAX_ROWS:raise FormatError('mapping','Expected bounded exact target map')
  targets={}
  for k,v in translations.items():
   if type(k) is not str or not acceptable(v,allow_lines):raise FormatError('mapping','Invalid key or unsafe target')
   targets[k]=v
  if not same(capture(document),original):raise FormatError('snapshot','Snapshot changed')
  fresh=self.parse(original.raw,value)
  if not same(fresh,original):raise FormatError('snapshot','Snapshot differs from source')
  available={unit.key:unit.source for unit in fresh.units};names=dict(fresh.state.entries)
  if any(key not in available for key in targets):raise FormatError('mapping','Unknown key')
  if allow_lines:
   for key,target in targets.items():
    if binary.linebreaks(available[key])!=binary.linebreaks(target):raise FormatError('line_break_count','Preserve the original number of LF line breaks.',key)
  changes={names[k]:v for k,v in targets.items() if available[k]!=v}
  try:result=binary.edit(original.raw,changes,allow_lines=allow_lines)
  except (binary.Refused,UnicodeError) as exc:raise FormatError('format','Cannot safely render text map') from exc
  self.cancellation.check()
  if not same(capture(document),original):raise FormatError('snapshot','Snapshot changed')
  verified=self.parse(result,value)
  if [(x.key,x.source) for x in verified.units]!=[(x.key,targets.get(x.key,x.source)) for x in fresh.units]:raise FormatError('format','Editable projection changed')
  return result
