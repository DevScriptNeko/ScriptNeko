# SPDX-License-Identifier: GPL-3.0-only
"""Bounded virtual XML document with an independently rechecked selector set."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import struct

from scriptneko.sdk import Cancellation, Document, FormatError, Unit
from .xml_dialogue import DISPLAY_VARIANT as XML_DISPLAY_VARIANT, TokyoDarkXml, VARIANT as XML_VARIANT, safe_text
from .xml_dialogue import MULTILINE_VARIANT as XML_MULTILINE_VARIANT, editable_text
from .xml_dialogue import LEADING_TEXT_VARIANT as XML_LEADING_TEXT_VARIANT
from .xml_dialogue import SCENE_SYMBOL_VARIANT as XML_SCENE_SYMBOL_VARIANT
from .xml_dialogue import CREDIT_SYMBOL_VARIANT as XML_CREDIT_SYMBOL_VARIANT
from .selector import TV_CHOICE_PARENT, TV_CHOICE_PATH, TV_CHOICE_SUFFIX, is_speaker_path
from xml.etree import ElementTree

FORMAT='vn_tokyo_dark_selected:virtual-xml'
VARIANT='tokyo-dark-selected-xml-v1'
DISPLAY_VARIANT='tokyo-dark-selected-display-xml-v1'
MULTILINE_VARIANT='tokyo-dark-selected-multiline-xml-v1'
LEADING_TEXT_VARIANT='tokyo-dark-selected-leading-text-xml-v1'
SCENE_SYMBOL_VARIANT='tokyo-dark-selected-scene-symbols-xml-v1'
EXACT_NAMES_VARIANT='tokyo-dark-selected-exact-names-xml-v1'
TV_CHOICE_VARIANT='tokyo-dark-selected-tv-choice-xml-v1'
CREDIT_SYMBOL_VARIANT='tokyo-dark-selected-credit-symbols-xml-v1'
LATER_VARIANTS=(TV_CHOICE_VARIANT,CREDIT_SYMBOL_VARIANT)
XML_VARIANTS={VARIANT:XML_VARIANT,DISPLAY_VARIANT:XML_DISPLAY_VARIANT,
              MULTILINE_VARIANT:XML_MULTILINE_VARIANT,LEADING_TEXT_VARIANT:XML_LEADING_TEXT_VARIANT,
              SCENE_SYMBOL_VARIANT:XML_SCENE_SYMBOL_VARIANT,EXACT_NAMES_VARIANT:XML_SCENE_SYMBOL_VARIANT,
              TV_CHOICE_VARIANT:XML_SCENE_SYMBOL_VARIANT,CREDIT_SYMBOL_VARIANT:XML_CREDIT_SYMBOL_VARIANT}
MAGIC=b'SNTDX1\x00'
LINKED_MAGIC=b'SNTDX2\x00'
MAX_PROOF=2*1024*1024
MAX_XML=8*1024*1024
MAX_SELECTORS=100000
PATH=re.compile(r'/textscript/levels(?:/[A-Za-z_][A-Za-z0-9_.-]{0,99})+\Z')
DISPLAY_PATH=re.compile(r'/textscript/(?:UI|KScredits)(?:/[A-Za-z_][A-Za-z0-9_.-]{0,99})+\Z')

def fail(code,message):raise FormatError(code,message)
def config(value):
 if type(value) is not dict or len(value)!=1 or type(value.get('variant')) is not str or value['variant'] not in XML_VARIANTS:
  fail('config','Exact Tokyo Dark virtual XML configuration required')

def selectors(value):
 if type(value) is not tuple or len(value)>MAX_SELECTORS:fail('proof','Selector proof exceeds its bound')
 if any(type(path) is not str or len(path)>3200 or not (PATH.fullmatch(path) or DISPLAY_PATH.fullmatch(path)) for path in value):fail('proof','Selector path is outside the supported grammar')
 if tuple(sorted(set(value)))!=value:fail('proof','Selector paths must be sorted and unique')
 return value

def proof_bytes(value, links=None):
 approved=selectors(value)
 payload=list(approved)
 if links is not None:
  if (type(links) is not tuple or len(links)>len(approved)
      or any(type(row) is not tuple or len(row)!=2 or any(type(path) is not str or len(path)>3200 or PATH.fullmatch(path) is None for path in row)
             or not is_speaker_path(row[1],True) for row in links)):
   fail('proof','Speaker proof has unsupported links')
  body_paths=tuple(row[0] for row in links)
  if tuple(sorted(set(body_paths)))!=body_paths or not set(body_paths)<=set(approved):
   fail('proof','Speaker proof body paths must be unique approved selectors')
  payload={'selectors':payload,'speakers':[list(row) for row in links]}
 encoded=json.dumps(payload,ensure_ascii=True,separators=(',',':')).encode('ascii')
 if len(encoded)>MAX_PROOF:fail('limit','Selector proof exceeds byte bound')
 return encoded

def wrap(xml,proof,links=None):
 if type(xml) is not bytes or not 0<len(xml)<=MAX_XML:fail('limit','XML input exceeds bound')
 encoded=proof_bytes(proof,links)
 return (MAGIC if links is None else LINKED_MAGIC)+struct.pack('>I',len(encoded))+encoded+xml

def unwrap(raw,*,with_speakers=False):
 if (type(raw) is not bytes or not raw.startswith((MAGIC,LINKED_MAGIC))
     or not len(MAGIC)+5<=len(raw)<=len(MAGIC)+4+MAX_PROOF+MAX_XML):
  fail('limit','Expected a bounded Tokyo Dark virtual document')
 size=struct.unpack_from('>I',raw,len(MAGIC))[0];start=len(MAGIC)+4
 if size>MAX_PROOF or start+size>=len(raw):fail('proof','Invalid selector proof framing')
 payload=raw[start:start+size]
 try:items=json.loads(payload.decode('ascii','strict'))
 except (ValueError,UnicodeError,RecursionError) as error:raise FormatError('proof','Invalid selector proof') from error
 links=None
 if raw.startswith(LINKED_MAGIC):
  if (type(items) is not dict or set(items)!={'selectors','speakers'} or type(items['speakers']) is not list
      or len(items['speakers'])>MAX_SELECTORS or any(type(row) is not list for row in items['speakers'])):
   fail('proof','Invalid linked selector proof')
  links=tuple(tuple(row) for row in items['speakers'])
  items=items['selectors']
 if type(items) is not list:fail('proof','Selector proof must be a list')
 proof=selectors(tuple(items))
 if payload!=proof_bytes(proof,links):fail('proof','Selector proof must use canonical encoding')
 xml=raw[start+size:]
 if len(xml)>MAX_XML:fail('limit','XML input exceeds bound')
 return (xml,proof,links) if with_speakers else (xml,proof)


@dataclass(frozen=True,slots=True)
class Snapshot:
 digest:str
 keys:tuple

def capture(doc):
 if (type(doc) is not Document or type(doc.format_id) is not str or doc.format_id!=FORMAT
     or type(doc.api_version) is not int or doc.api_version!=1 or type(doc.raw) is not bytes
     or len(doc.raw)>len(MAGIC)+4+MAX_PROOF+MAX_XML or type(doc.units) is not tuple
     or len(doc.units)>MAX_SELECTORS or type(doc.diagnostics) is not tuple or doc.diagnostics
     or type(doc.state) is not Snapshot):fail('snapshot','Virtual document snapshot is invalid')
 state=doc.state
 if (type(state.digest) is not str or len(state.digest)!=64 or type(state.keys) is not tuple
     or len(state.keys)!=len(doc.units) or any(type(k) is not str for k in state.keys)):
  fail('snapshot','Virtual document private state is invalid')
 units=[]
 for i,u in enumerate(doc.units):
  if (type(u) is not Unit or type(u.key) is not str or len(u.key)>4096 or type(u.source) is not str
      or len(u.source)>100000 or u.target is not None
      or (u.speaker is not None and (type(u.speaker) is not str or not 1<=len(u.speaker)<=200 or not safe_text(u.speaker)))
      or type(u.gender) is not str or u.gender!='unknown' or type(u.order) is not int or u.order!=i):
   fail('snapshot','Virtual document unit is invalid')
  units.append((u.key,u.source,u.order,u.speaker))
 if state.keys!=tuple(x[0] for x in units):fail('snapshot','Virtual document unit keys changed')
 return (doc.format_id,doc.api_version,doc.raw,tuple(units),state.digest,state.keys,doc.diagnostics)

def targets(mapping):
 if not isinstance(mapping,Mapping):fail('mapping','Translation targets require a mapping')
 try:
  if not 0<=len(mapping)<=MAX_SELECTORS:fail('limit','Translation target count exceeds bound')
  expected=len(mapping); out={};total=0
  for key,value in mapping.items():
   if len(out)>=expected or type(key) is not str or len(key)>4096 or key in out or type(value) is not str:
    fail('mapping','Translation targets are malformed')
   if len(value)>100000:fail('limit','Translation target exceeds bound')
   total+=len(value)
   if total>MAX_XML:fail('limit','Translation target aggregate exceeds bound')
   out[key]=value
  if len(out)!=expected or len(mapping)!=expected:fail('mapping','Translation target mapping changed')
  return out
 except FormatError:raise
 except Exception as error:raise FormatError('mapping','Cannot capture translation targets') from error

class SelectedXML:
 api_version=1;version='1.0.0';format_id=FORMAT
 def __init__(self,cancellation=None):self.cancellation=cancellation if cancellation is not None else Cancellation()
 def validate_config(self,value):config(value)
 def parse(self,raw,value):
  config(value);self.cancellation.check();xml,proof,links=unwrap(raw,with_speakers=True)
  display=value['variant']!=VARIANT
  if not display and any(DISPLAY_PATH.fullmatch(path) for path in proof):fail('proof','Display paths require the display variant')
  exact_names=value['variant']==EXACT_NAMES_VARIANT or value['variant'] in LATER_VARIANTS
  if not exact_names and any(not is_speaker_path(name,False) for _,name in (links or ())):fail('proof','Exact name links require their own variant')
  if exact_names and any(is_speaker_path(path,True) for path in proof):fail('proof','Speaker names are immutable')
  xml_config={'variant':XML_VARIANTS[value['variant']]}
  original=TokyoDarkXml(self.cancellation).parse(xml,xml_config);eligible=set(proof);units=[]
  if value['variant'] in LATER_VARIANTS:
   root=ElementTree.fromstring(xml)
   parent='.'+TV_CHOICE_PARENT.removeprefix('/textscript')
   matches=root.findall(parent+'/'+TV_CHOICE_SUFFIX)
   direct=root.findall(parent+TV_CHOICE_SUFFIX)
   if len(matches)!=1 or matches!=direct or TV_CHOICE_PATH not in eligible:fail('proof','TV choice XML match differs')
  facts={}
  for unit,span in zip(original.units,original.state.spans,strict=True):
   self.cancellation.check()
   if span.unique:facts['/'+'/'.join(name for name,_ in span.path)]=unit
  speakers={}
  for body,name in links or ():
   unit=facts.get(name)
   if unit is not None and len(unit.source)<=200 and safe_text(unit.source):
    speakers[body]=unit.source
  for path,unit in facts.items():
   if path in eligible:units.append(Unit(unit.key,unit.source,speaker=speakers.get(path),order=len(units)))
  units=tuple(units)
  return Document(FORMAT,raw,units,Snapshot(sha256(raw).hexdigest(),tuple(u.key for u in units)))
 def render(self,document,translations,value):
  config(value);private=capture(document);chosen=targets(translations)
  if capture(document)!=private:fail('snapshot','Virtual document changed during capture')
  checked=self.parse(private[2],value)
  if capture(checked)!=private:fail('snapshot','Virtual document differs from original parse')
  known={unit.key:unit.source for unit in checked.units}
  xml_variant=XML_VARIANTS[value['variant']]
  multiline=xml_variant in (XML_MULTILINE_VARIANT,XML_LEADING_TEXT_VARIANT,XML_SCENE_SYMBOL_VARIANT)
  if any(key not in known for key in chosen):fail('text','Unknown text key')
  if xml_variant!=XML_CREDIT_SYMBOL_VARIANT and any(not editable_text(target,multiline,
      xml_variant==XML_SCENE_SYMBOL_VARIANT and key.startswith('/textscript[1]/levels[1]/'))
      for key,target in chosen.items()):fail('text','Unsafe target')
  xml,proof,links=unwrap(private[2],with_speakers=True);parent=TokyoDarkXml(self.cancellation)
  xml_config={'variant':XML_VARIANTS[value['variant']]}
  original=parent.parse(xml,xml_config)
  updated=parent.render(original,chosen,xml_config)
  output=wrap(updated,proof,links);fresh=self.parse(output,value)
  expected=tuple((u.key,chosen.get(u.key,u.source),u.order,u.speaker) for u in checked.units)
  if tuple((u.key,u.source,u.order,u.speaker) for u in fresh.units)!=expected:fail('verification','Edited projection differs')
  if capture(document)!=private:fail('snapshot','Virtual document changed during rendering')
  return output
