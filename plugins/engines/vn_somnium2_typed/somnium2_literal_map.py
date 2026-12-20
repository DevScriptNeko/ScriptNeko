# SPDX-License-Identifier: GPL-3.0-only
"""Native PsyncA string maps with immutable ordered message control tokens."""
from dataclasses import dataclass
from hashlib import sha256
import re
from scriptneko.sdk import Document,FormatError,Unit
from . import binary
from .text_controls import literal,controls

FORMAT='vn_somnium2_typed:somnium2-literal-map'
CONFIG={'variant':'somnium2-messagepack-controls-v1'}
KEY=re.compile(r'[0-9]{3}_[0-9]{3}\Z')

@dataclass(frozen=True)
class State:
 inner:bytes
 entries:tuple

class Somnium2LiteralMap:
 api_version=1;version='1.0.0';format_id=FORMAT
 @staticmethod
 def validate_config(config):
  if dict(config)!=CONFIG:raise FormatError('config','Select exact native Somnium2 message controls')
 def parse(self,raw,config):
  self.validate_config(config)
  try:inner=binary.unpack(raw);rows=binary.read_map(inner)
  except (binary.Refused,UnicodeError) as error:raise FormatError('format','Unsupported native MessagePack string map') from error
  units=[];entries=[]
  for key,value,_,_ in rows:
   if KEY.fullmatch(key) and literal(value):
    unit='entry-'+sha256(key.encode()).hexdigest();units.append(Unit(unit,value,order=len(units)));entries.append((unit,key))
  return Document(FORMAT,raw,tuple(units),State(inner,tuple(entries)))
 def render(self,document,replacements,config):
  if type(document)is not Document or type(replacements)is not dict:raise FormatError('snapshot','Expected original native map snapshot')
  before=self.parse(document.raw,config)
  if before!=document or before.state!=document.state:raise FormatError('snapshot','Native map snapshot changed')
  known={u.key:u.source for u in before.units};names=dict(before.state.entries)
  for key,value in replacements.items():
   if key not in known or not literal(value) or controls(known[key])!=controls(value):raise FormatError('controls','Preserve ordered native message controls')
  changes={names[k]:v for k,v in replacements.items() if v!=known[k]}
  if not changes:return document.raw
  pieces=[];pos=0
  try:
   for key,_,start,end in binary.read_map(before.state.inner):
    if key in changes:pieces.extend((before.state.inner[pos:start],binary.string(changes[key])));pos=end
   pieces.append(before.state.inner[pos:]);result=binary.pack_literal(b''.join(pieces));fresh=self.parse(result,config)
  except binary.Refused as error:raise FormatError('limit','Edited native map exceeds its byte budget') from error
  if [(u.key,u.source) for u in fresh.units]!=[(u.key,replacements.get(u.key,u.source)) for u in before.units]:raise FormatError('verify','Native map changed text identities or opaque values')
  return result
