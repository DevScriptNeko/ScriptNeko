# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded ZeroFormatter lazy string dictionary reader/writer.

Format facts: https://github.com/neuecc/ZeroFormatter#wire-format-specification
No upstream implementation is imported; bucket hashes and chains are immutable.
"""
from dataclasses import dataclass
from hashlib import sha256
from struct import pack, unpack_from
import re
from scriptneko.sdk import Document, FormatError, Unit
from .binary import LIMIT, linebreaks
from .text_controls import literal,controls

ID='vn_somnium2_typed:zero-string-map'
VARIANT='psynca-zeroformatter-lazy-string-map-v1'
KEY=re.compile(r'[0-9]{3}_[0-9]{3}\Z')
MAX_ROWS=10000

def fail(message):raise FormatError('layout',message)

@dataclass(frozen=True)
class Layout:
 start:int
 offsets:tuple
 active:tuple
 rows:tuple

@dataclass(frozen=True)
class State:
 layout:Layout
 entries:tuple


def inspect(raw):
 if type(raw)is not bytes or not 28<=len(raw)<=LIMIT:fail('Native lazy dictionary exceeds its byte bounds')
 def num(pos):
  if not 0<=pos<=len(raw)-4:fail('Truncated native dictionary integer')
  return unpack_from('<i',raw,pos)[0]
 total,count,buckets=num(0),num(4),num(8)
 if total!=len(raw) or not 0<=count<=MAX_ROWS or not 1<=buckets<=MAX_ROWS:fail('Invalid native dictionary header')
 start=12+4*buckets;size,capacity=num(start),num(start+4)
 if start+size!=len(raw) or not 1<=capacity<=MAX_ROWS or count>capacity:fail('Invalid native dictionary entry extent')
 offsets=tuple(num(start+8+4*i) for i in range(capacity))
 if offsets[0]!=8+4*capacity or offsets!=tuple(sorted(set(offsets))) or offsets[-1]>=size:fail('Invalid native dictionary entry offsets')
 rows=[]
 for i,offset in enumerate(offsets):
  pos=start+offset;stop=start+(offsets[i+1] if i+1<capacity else size)
  hashcode,next_entry=num(pos),num(pos+4);pos+=8;values=[];value_start=None
  for field in range(2):
   if field==1:value_start=pos
   length=num(pos);pos+=4
   if length==-1:values.append(None)
   elif not 0<=length<=65536 or pos+length>stop:fail('Invalid native dictionary string extent')
   else:
    try:values.append(raw[pos:pos+length].decode('utf8','strict'))
    except UnicodeError as error:raise FormatError('encoding','Native dictionary requires strict UTF8') from error
    pos+=length
  if pos!=stop:fail('Unknown native dictionary entry suffix')
  rows.append((hashcode,next_entry,*values,value_start,stop))
 active=set();keys=set()
 for bucket in range(buckets):
  item=num(12+4*bucket)
  while item!=-1:
   if not 0<=item<capacity or item in active:fail('Native dictionary chain is cyclic, shared or outside bounds')
   active.add(item);hashcode,nxt,key,value,_,_=rows[item]
   if hashcode<0 or hashcode%buckets!=bucket or type(key)is not str or not key or key in keys:fail('Invalid native dictionary hash bucket or key')
   keys.add(key);item=nxt
 if len(active)!=count:fail('Native dictionary active count differs from bucket chains')
 return Layout(start,offsets,tuple(sorted(active)),tuple(rows))


class ZeroStringMap:
 api_version=1;version='1.0.0';format_id=ID
 @staticmethod
 def validate_config(config):
  if dict(config)!={'variant':VARIANT}:fail('Select the exact native lazy string dictionary variant')
 def parse(self,raw,config):
  self.validate_config(config);layout=inspect(raw);units=[];entries=[]
  for i in layout.active:
   _,_,key,value,_,_=layout.rows[i]
   if not KEY.fullmatch(key) or not literal(value):continue
   unit='entry-'+sha256(key.encode()).hexdigest();entries.append((unit,key));units.append(Unit(unit,value,order=len(units)))
  return Document(ID,raw,tuple(units),State(layout,tuple(entries)))
 def render(self,document,replacements,config):
  if type(document)is not Document or type(replacements)is not dict:fail('Expected original native dictionary document')
  fresh=self.parse(document.raw,config)
  if document!=fresh or document.state!=fresh.state:fail('Native dictionary snapshot changed')
  known={u.key:u.source for u in fresh.units};entries=dict(fresh.state.entries)
  for key,value in replacements.items():
   if key not in known or not literal(value) or controls(known[key])!=controls(value):fail('Unsafe native dictionary target')
  changes={entries[k]:v for k,v in replacements.items() if v!=known[k]}
  if not changes:return document.raw
  layout=fresh.state.layout;parts=[];offsets=[];position=8+4*len(layout.offsets)
  for i,offset in enumerate(layout.offsets):
   _,_,key,_,value_start,stop=layout.rows[i];start=layout.start+offset
   if i in layout.active and key in changes:
    body=changes[key].encode('utf8');part=document.raw[start:value_start]+pack('<i',len(body))+body
   else:part=document.raw[start:stop]
   offsets.append(position);parts.append(part);position+=len(part)
  inner=pack('<ii',position,len(offsets))+b''.join(pack('<i',v) for v in offsets)+b''.join(parts)
  prefix=document.raw[4:layout.start];result=pack('<i',4+len(prefix)+len(inner))+prefix+inner
  after=self.parse(result,config)
  if [(u.key,u.source) for u in after.units]!=[(u.key,replacements.get(u.key,u.source)) for u in fresh.units]:fail('Native lazy dictionary edit verification failed')
  if tuple(row[:3] for row in after.state.layout.rows)!=tuple(row[:3] for row in layout.rows):fail('Native dictionary hash links or keys changed')
  return result
