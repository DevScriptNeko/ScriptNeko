# SPDX-License-Identifier: GPL-3.0-only
"""Exact aggregate UTF-8 preflight before native text/derived reconstruction."""
from collections.abc import Mapping
from collections import Counter
import re
from . import literals as native
LIMIT=16*1024*1024

def encoded_length(value):
 if (type(value) is not str or not value or value!=value.strip(' \t') or len(value)>1000000
     or any(ord(c)<32 or c in '^@\\_~#{}%$[]\x7f\x85\u2028\u2029' or 0xD800<=ord(c)<=0xDFFF for c in value)
     or re.search(r'![swd]',value) or value.endswith('/')):
  native.fail('text','Targets must retain bounded plain literal syntax and boundaries')
 # Each temporary is independently bounded by four UTF-8 bytes per scalar.
 return len(value.encode('utf-8'))

def prepare(document,changes,*,include_footer=False):
 if not isinstance(changes,Mapping):native.fail('unit','Expected a target mapping')
 known={u.key:u.source for u in document.units};caretkeys={u.key for u in document.state.caret.units}
 if len(changes)>len(known):native.fail('unit','Too many target keys')
 frozen={};lengths={}
 for ordinal,(key,value) in enumerate(changes.items()):
  if ordinal>=len(known) or type(key) is not str or key not in known or key in frozen:native.fail('unit','Unknown or repeated target key')
  n=encoded_length(value)
  if key not in caretkeys and '"' in value:native.fail('text','Command caption cannot introduce a quote delimiter')
  frozen[key]=value;lengths[key]=n
 if len(frozen)!=len(changes):native.fail('unit','Unstable target mapping')
 # Every shadow measurement is a second physical occurrence of exactly the
 # same reconstructed display fragment, not an independent target field.
 duplicates=Counter();whole=native.all_caret(document.raw)
 for pair in native.measurement_pairs(include_footer):
  keys=[key for key,a,z in whole.state.spans if key.startswith('line-'+str(pair['display_line'])+'-')]
  if len(keys)!=pair['segments']:native.fail('measurement','Derived fragment identities changed')
  duplicates.update(keys)
 planned=len(document.raw)
 for key,value in frozen.items():
  difference=lengths[key]-len(known[key].encode('utf-8'))
  planned+=difference*(1+duplicates[key])
  if include_footer and key==native._FOOTNOTE_KEY:
   original_anomaly=(native.sha256(known[key].encode('utf-8')).hexdigest()==native._FOOTNOTE_SOURCE)
   target_anomaly=(native.sha256(value.encode('utf-8')).hexdigest()==native._FOOTNOTE_SOURCE)
   planned+=2*(original_anomaly-target_anomaly)
 if not 0<planned<=LIMIT:native.fail('limit','Rendered native script including derived measurements exceeds16MiB')
 return frozen,planned

class CompleteScriptLiterals(native.CompleteScriptLiterals):
 version='1.1.1'
 def render(self,document,changes,config):
  before=self.parse(document.raw,config)
  if before!=document:native.fail('snapshot','Original script projection changed')
  frozen,planned=prepare(before,changes,include_footer=config.get('couple_footer_measurement') is True)
  output=super().render(before,frozen,config)
  if len(output)!=planned or len(output)>LIMIT:native.fail('limit','Native writer differs from the preflight byte plan')
  return output


class TimedSubtitleLiterals(native.TimedSubtitleLiterals):
 version='1.0.1'
 def render(self,document,changes,config):
  before=self.parse(document.raw,config)
  if before!=document:native.fail('snapshot','Original subtitle projection changed')
  if not isinstance(changes,Mapping):native.fail('unit','Expected a subtitle target mapping')
  known={u.key:u.source for u in before.units}
  if len(changes)>len(known):native.fail('unit','Too many subtitle target keys')
  frozen={};planned=len(before.raw)
  for ordinal,(key,value) in enumerate(changes.items()):
   if ordinal>=len(known) or type(key) is not str or key not in known or key in frozen:native.fail('unit','Unknown or repeated subtitle key')
   if type(value) is not str or len(value)>65536:native.fail('limit','One subtitle target exceeds the complete file budget')
   n=encoded_length(value)
   if '"' in value:native.fail('text','Retain the qualified subtitle literal grammar')
   planned+=n-len(known[key].encode('utf-8'));frozen[key]=value
  if len(frozen)!=len(changes):native.fail('unit','Unstable subtitle target mapping')
  if not 0<planned<=65536:native.fail('limit','Rendered native subtitle file exceeds64KiB')
  output=super().render(before,frozen,config)
  if len(output)!=planned or len(output)>65536:native.fail('limit','Subtitle writer differs from preflight byte plan')
  return output
