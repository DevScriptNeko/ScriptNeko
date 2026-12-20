# SPDX-License-Identifier: GPL-3.0-only
"""Bounded explicit WEE XML within the exact 2018.4.36f1 TextAsset shape."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from scriptneko.sdk import Cancellation,Document,FormatError,Unit
from .textasset_v17 import decode,encode
from . import wee_xml

VARIANT='unity2018-wee-xml-row-utf8-v1'
WEE3_VARIANT='unity2018-wee3-xml-row-utf8-v1'
VARIANTS={VARIANT:'2018.4.36f1',WEE3_VARIANT:'2018.4.0f1'}
FORMAT='vn_unity_wee_xml:rows'
MAX_UNITS=wee_xml.MAX_ROWS
MAX_TARGET_BYTES=wee_xml.MAX_XML

def fail(code,message):raise FormatError(code,message)

def config(value):
 if not isinstance(value,Mapping):fail('config','Explicit configuration required')
 try:
  items=[]
  for pair in value.items():
   if len(items)>=3:fail('config','Too many configuration keys')
   items.append(pair)
 except FormatError:raise
 except Exception as e:raise FormatError('config','Configuration cannot be captured') from e
 if len(items)!=3 or any(type(k) is not str for k,v in items):fail('config','Unexpected configuration keys')
 d=dict(items)
 if len(d)!=3 or set(d)!={'variant','unity_version','language'} or any(type(v) is not str for v in d.values()) or d['variant'] not in VARIANTS or d['unity_version']!=VARIANTS[d['variant']] or d['language'] not in ('en','ja'):
  fail('config','Pin exact variant, Unity version and EN or JA source language')
 return d

@dataclass(frozen=True)
class Snapshot:
 language:str
 digest:str
 rows:tuple

def capture(doc):
 if type(doc) is not Document or type(doc.format_id) is not str or doc.format_id!=FORMAT or type(doc.raw) is not bytes or len(doc.raw)>2*1024*1024 or type(doc.api_version) is not int or doc.api_version!=1 or type(doc.diagnostics) is not tuple or doc.diagnostics or type(doc.units) is not tuple or len(doc.units)>MAX_UNITS or type(doc.state) is not Snapshot:
  fail('snapshot','Expected bounded exact XML snapshot')
 st=doc.state
 if type(st.language) is not str or st.language not in ('en','ja') or type(st.digest) is not str or len(st.digest)!=64 or any(c not in '0123456789abcdef' for c in st.digest) or type(st.rows) is not tuple or len(st.rows)!=len(doc.units):fail('snapshot','XML snapshot shape changed')
 units=[];rows=[]
 for i,(u,r) in enumerate(zip(doc.units,st.rows,strict=True)):
  if (type(u) is not Unit or type(u.key) is not str or not 1<=len(u.key)<=64 or type(u.source) is not str or len(u.source)>wee_xml.MAX_VALUE or u.target is not None or type(u.gender) is not str or u.gender!='unknown' or type(u.order) is not int or u.order!=i or type(r) is not wee_xml.Row or type(r.key) is not str or type(r.value) is not str or len(r.value)>wee_xml.MAX_VALUE or r.key!=u.key or r.value!=u.source or type(r.start) is not int or type(r.end) is not int or not 0<=r.start<=r.end<=wee_xml.MAX_XML):fail('snapshot','XML unit shape changed')
  speaker=r.speaker
  if (speaker is not None and (type(speaker) is not str or wee_xml.character_name(speaker)!=speaker)
      or type(u.speaker) is not type(speaker) or u.speaker!=speaker):fail('snapshot','XML character metadata changed')
  units.append(Unit(u.key,u.source,None,speaker,'unknown',u.order));rows.append(wee_xml.Row(r.key,r.value,r.start,r.end,speaker))
 return Document(doc.format_id,doc.raw,tuple(units),Snapshot(st.language,st.digest,tuple(rows)),(),1)

def same(a,b):
 return (a.format_id==b.format_id and a.raw==b.raw and a.units==b.units and a.state==b.state and a.diagnostics==b.diagnostics and a.api_version==b.api_version)

def unchanged(original,private):
 if not same(capture(original),private):fail('snapshot','Caller changed the XML snapshot')

class WeeXmlFormat:
 api_version=1
 version='1.0.0'
 format_id=FORMAT
 def __init__(self,cancellation=None):self.cancellation=cancellation if cancellation is not None else Cancellation()
 def validate_config(self,value):config(value)
 def parse(self,raw,value):
  cfg=config(value);self.cancellation.check();native=decode(raw)
  try: rows=wee_xml.parse(native.text.encode('utf-8','strict'),cfg['language'],self.cancellation.check)
  except wee_xml.InvalidXML as e:raise FormatError('xml','Unsupported WEE XML grammar') from e
  units=tuple(Unit(r.key,r.value,speaker=r.speaker,order=i) for i,r in enumerate(rows))
  return Document(FORMAT,raw,units,Snapshot(cfg['language'],sha256(raw).hexdigest(),rows))
 def render(self,document,translations,value):
  private=capture(document);cfg=config(value);unchanged(document,private)
  if not isinstance(translations,Mapping):fail('mapping','Targets require a bounded mapping')
  try:
   targets={}
   for k,v in translations.items():
    if type(k) is not str or k in targets or len(targets)>=MAX_UNITS:fail('mapping','Invalid target key')
    targets[k]=v
  except FormatError:raise
  except Exception as e:raise FormatError('mapping','Targets could not be captured') from e
  unchanged(document,private);baseline=self.parse(private.raw,cfg)
  if not same(private,baseline):fail('snapshot','XML snapshot no longer matches source')
  total=0
  for k,v in targets.items():
   if type(v) is not str or len(v)>wee_xml.MAX_VALUE or not wee_xml.plain(v):fail('mapping','Targets must be bounded plain strings')
   try:total+=len(v.encode('utf-8','strict'))
   except UnicodeError as e:raise FormatError('text','Invalid target Unicode') from e
   if total>MAX_TARGET_BYTES:fail('limit','Target text exceeds bound')
  native=decode(private.raw)
  try:xml=wee_xml.render(native.text.encode('utf-8','strict'),cfg['language'],targets,self.cancellation.check)
  except wee_xml.InvalidXML as e:raise FormatError('xml','Unknown key or unsupported target') from e
  out=encode(native,xml.decode('utf-8','strict'));fresh=self.parse(out,cfg)
  expected=[(u.key,targets.get(u.key,u.source),u.speaker) for u in baseline.units]
  if [(u.key,u.source,u.speaker) for u in fresh.units]!=expected:fail('snapshot','Native result changed its XML projection')
  unchanged(document,private)
  return out
