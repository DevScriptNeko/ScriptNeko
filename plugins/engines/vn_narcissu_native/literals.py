# SPDX-License-Identifier: GPL-3.0-only
"""Independent exact-source displayed command/subtitle spans; no execution."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json,re
from scriptneko.sdk import Document,Unit,FormatError
from ._caret import PlainPonscripterLiterals,_control
ID='vn_narcissu_native:complete-script-literals';SUBID='vn_narcissu_native:timed-subtitle-literals'
VARIANT='narcissu2-exact-program-caret-and-command-literals-v1';SUBVARIANT='narcissu2-timed-native-subtitle-literals-v1'

def fail(code,message):raise FormatError(code,message)
def spans(value,start,key):
 out=[];at=left=0;ordinal=0
 def emit(end):
  text=value[left:end];a=len(text)-len(text.lstrip(' \t'));z=len(text.rstrip(' \t'))
  if a<z:out.append((key+'-'+str(ordinal),start+left+a,start+left+z))
 while at<len(value):
  end=_control(value,at,1)
  if end is None:at+=1
  else:emit(at);ordinal+=1;at=left=end
 emit(len(value));return out

def extras(text):
 out=[];offset=0;label=None
 for n,line in enumerate(text.splitlines(keepends=True),1):
  content=line.rstrip('\r\n');s=content.lstrip(' \t')
  lm=re.fullmatch(r'\*([A-Za-z_][A-Za-z_0-9]*)[ \t]*(?:;.*)?',s)
  if lm:label=lm[1]
  menu=re.fullmatch(r'[ \t]*(?:csel[ \t]+)?\^(\*\*%\.)([^\^]*)\^[ \t]*,[ \t]*\*[A-Za-z_0-9]+[ \t]*,?[ \t]*',content)
  if menu:out.extend(spans(menu[2],offset+menu.start(2),'menu-'+str(n)))
  if s and not s.startswith(('^',';','*')):
   quotes=list(re.finditer(r'"([^"\r\n]*)"',content))
   for i,m in enumerate(quotes):
    value=m[1];begin=None
    if i==0 and re.match(r'(?:caption|versionstr|say)\b',s,re.I):begin=0
    elif i==0 and label=='get_month' and re.match(r'if[ \t]+%temp_num[ \t]*==[ \t]*(?:0[1-9]|1[0-2])[ \t]+mov[ \t]+\$temp_str[ \t]*,',s,re.I):begin=0
    elif i==0 and re.match(r'mov[ \t]+\$sys_midasi[ \t]*,',s,re.I):begin=1 if value.startswith('^') else 0
    elif value.lower().startswith(':s') and '^' in value:begin=value.index('^')+1
    if begin is not None:out.extend(spans(value[begin:],offset+m.start(1)+begin,'command-'+str(n)+'-quote-'+str(i)))
  offset+=len(line)
 return tuple(out)

def patch(text,items,changes):
 out=[];at=0
 for key,a,z in sorted(items,key=lambda item:item[1]):
  value=changes.get(key,text[a:z]);out.extend((text[at:a],value));at=z
 out.append(text[at:]);return ''.join(out)
def changes_checked(document,changes,*,forbid_quote=True):
 if not isinstance(changes,Mapping) or set(changes)-{u.key for u in document.units}:fail('unit','Unknown literal key')
 for key,value in changes.items():
  if type(value) is not str or not value or value!=value.strip(' \t') or len(value)>1000000 or any(ord(c)<32 or c in '^@\\_~#{}%$[]\x7f\x85\u2028\u2029' or (forbid_quote and c=='"') for c in value) or re.search(r'![swd]',value) or value.endswith('/'):fail('text','Targets must retain plain literal syntax and boundaries')

@dataclass(frozen=True)
class Snapshot:
 digest:str
 text:str
 caret:object
 extra:tuple

SCOPE_SHA256='9fb73042735da787e7d84f8153c86c408ca49eaf09258c878d3499857d289c9f'
def scope():
 with Path(__file__).with_name('scope.json').open('rb') as f:raw=f.read(65537)
 raw=raw.replace(b'\r\n',b'\n')
 if len(raw)>65536 or b'\r' in raw or sha256(raw).hexdigest()!=SCOPE_SHA256:fail('scope','Reviewed native literal scope changed')
 return json.loads(raw)
def config(locale):return scope()['locales'][locale]
def all_caret(raw):return PlainPonscripterLiterals().parse(raw,scope()['all_caret_config'])
def skeleton(text,items):
 at=0;out=[]
 for key,a,z in sorted(items,key=lambda item:item[1]):
  if a<at:fail('overlap','Native selected literal spans overlap')
  out.extend((text[at:a],'\x00'+key+'\x00'));at=z
 out.append(text[at:]);return sha256(''.join(out).encode()).hexdigest()
_FOOTNOTE_MEASUREMENT = 59271
_FOOTNOTE_DISPLAY = 59274
_FOOTNOTE_KEY = 'line-59274-control-8'
_FOOTNOTE_SOURCE = '5e7f3506f76d307a2362ddf421403a1132c9077c952f104ad1e17174bc706500'
_FOOTNOTE_OLD_MEASUREMENT = '32b1634c688169731650b4d84b3f07324341ac4f4f3be98623b6b516ec9001d9'

def measurement_pairs(include_footer):
 pairs=scope().get('measurement_pairs',[])
 if include_footer:
  pairs.append({'measurement_line':_FOOTNOTE_MEASUREMENT,'display_line':_FOOTNOTE_DISPLAY,'segments':9})
 return pairs

def derived_measurements(text,whole,*,require_equal=True,include_footer=False):
 # Pairs are numeric facts from the exact reviewed native source. Controls and
 # whitespace belong to their original measurement argument; only all literal
 # fragments are derived from the reconstructed display line, together.
 lines=text.splitlines(keepends=True);offsets=[];at=0
 for line in lines:offsets.append(at);at+=len(line)
 output=[];values={}
 for pair in measurement_pairs(include_footer):
  n=pair['measurement_line'];display=pair['display_line'];line=lines[n-1].rstrip('\r\n')
  if not re.match(r'[ \t]*(?:h_centreline|h_textheight)\b',line) or '^' not in line:fail('measurement','Reviewed measurement command changed')
  begin=line.index('^')+1;end=line.find('^',begin);end=len(line) if end<0 else end;body=line[begin:end]
  items=spans(body,offsets[n-1]+begin,'measurement-'+str(n));actual=[(k,a,z) for k,a,z in whole.state.spans if k.startswith('line-'+str(display)+'-')]
  if len(items)!=pair['segments'] or len(actual)!=len(items):fail('measurement','Reviewed derived display fragment identities changed')
  output.extend(items)
  for (key,a,z),(other,x,y) in zip(items,actual):
   before,after=text[a:z],text[x:y]
   if include_footer and n==_FOOTNOTE_MEASUREMENT and other==_FOOTNOTE_KEY:
    # The original visible fragment includes a source-only two-byte mark.
    # It stays exactly as shipped until the user replaces this fragment.
    if sha256(after.encode()).hexdigest()==_FOOTNOTE_SOURCE:
     after=after.replace('x'+chr(96),'',1)
     if sha256(after.encode()).hexdigest()!=_FOOTNOTE_OLD_MEASUREMENT:
      fail('measurement','Original footnote measurement witness changed')
   if require_equal and before!=after:fail('measurement','Native measurement prose differs from its reviewed display')
   values[key]=after
 return tuple(output),values

class CompleteScriptLiterals:
 api_version,version,format_id=1,'1.1.0',ID
 def validate_config(self,cfg):
  if (not isinstance(cfg,Mapping) or set(cfg) not in ({'variant','source_locale'},{'variant','source_locale','couple_footer_measurement'})
      or cfg['variant']!=VARIANT or cfg['source_locale'] not in ('en','ja')
      or ('couple_footer_measurement' in cfg and (cfg['source_locale']!='en' or cfg['couple_footer_measurement'] is not True))):
   fail('config','Select the exact native source branch and qualified footnote variant')
 def parse(self,raw,cfg):
  self.validate_config(cfg);base=PlainPonscripterLiterals().parse(raw,config(cfg['source_locale']));whole=all_caret(raw);text=base.state.text;extra=extras(text)
  include_footer=cfg.get('couple_footer_measurement') is True
  derived,_=derived_measurements(text,whole,include_footer=include_footer)
  fingerprint='footnote_program_skeleton_sha256' if include_footer else 'program_skeleton_sha256'
  if skeleton(text,whole.state.spans+extra+derived)!=scope()[fingerprint]:fail('program','Unreviewed native command/control program')
  # A native audio-file cue is not a certified character lookup. Preserve
  # its exact source metadata privately in the caret snapshot, never infer
  # character-list entries from filename or mixer-channel conventions.
  units=[Unit(u.key,u.source,speaker=None,order=i) for i,u in enumerate(base.units)]
  count=len(units);units.extend(Unit(k,text[a:z],order=count+i) for i,(k,a,z) in enumerate(extra))
  return Document(ID,raw,tuple(units),Snapshot(sha256(raw).hexdigest(),text,base,extra))
 def render(self,document,changes,cfg):
  before=self.parse(document.raw,cfg)
  if before!=document:fail('snapshot','Original script projection changed')
  changes_checked(document,changes,forbid_quote=False);caretkeys={u.key for u in before.state.caret.units};
  if any('"' in value for key,value in changes.items() if key not in caretkeys):fail('text','Command caption cannot introduce a quote delimiter')
  native=PlainPonscripterLiterals().render(before.state.caret,{k:v for k,v in changes.items() if k in caretkeys},config(cfg['source_locale']));text=native.decode('utf-8-sig');current=extras(text);text=patch(text,current,{k:v for k,v in changes.items() if k not in caretkeys});bom=b'\xef\xbb\xbf' if document.raw.startswith(b'\xef\xbb\xbf') else b'';whole=all_caret(bom+text.encode());derived,values=derived_measurements(text,whole,require_equal=False,include_footer=cfg.get('couple_footer_measurement') is True);text=patch(text,derived,values);result=(b'\xef\xbb\xbf' if document.raw.startswith(b'\xef\xbb\xbf') else b'')+text.encode();after=self.parse(result,cfg)
  if [(u.key,u.speaker) for u in after.units]!=[(u.key,u.speaker) for u in document.units] or any(u.source!=changes.get(old.key,old.source) for old,u in zip(document.units,after.units)):fail('projection','Native selected identities/targets changed')
  return result

class TimedSubtitleLiterals:
 api_version,version,format_id=1,'1.0.0',SUBID
 def validate_config(self,cfg):
  if not isinstance(cfg,Mapping) or set(cfg)!={'variant','slot'} or cfg['variant']!=SUBVARIANT or cfg['slot'] not in ('agilis','haeleth'):fail('config','Select the exact native subtitle slot')
 def parse(self,raw,cfg):
  self.validate_config(cfg)
  if type(raw) is not bytes or len(raw)>65536:fail('limit','Bounded native subtitles required')
  try:text=raw.decode('utf-8-sig')
  except UnicodeError:fail('encoding','UTF-8 subtitles required')
  items=[];offset=0
  for n,line in enumerate(text.splitlines(keepends=True),1):
   content=line.rstrip('\r\n');s=content.strip()
   if s and not s.startswith((';','define ')):
    m=re.match(r'[ \t]*[0-9]+(?:\.[0-9]+)?[ \t]*,[ \t]*[0-9]+(?:\.[0-9]+)?[ \t]*,[ \t]*[0-9]+[ \t]*,[ \t]*(.*)$',content)
    if not m or '^' not in m[1]:fail('subtitle','Unreviewed subtitle timing or display prefix')
    start=m.start(1)+m[1].index('^')+1;items.extend(spans(content[start:],offset+start,'subtitle-'+str(n)))
   offset+=len(line)
  if skeleton(text,items)!=scope()['subtitle_skeleton_sha256'][cfg['slot']]:fail('program','Subtitle controls changed')
  return Document(SUBID,raw,tuple(Unit(k,text[a:z],order=i) for i,(k,a,z) in enumerate(items)),(text,tuple(items)))
 def render(self,document,changes,cfg):
  if self.parse(document.raw,cfg)!=document:fail('snapshot','Subtitle projection changed')
  changes_checked(document,changes);text,items=document.state;result=(b'\xef\xbb\xbf' if document.raw.startswith(b'\xef\xbb\xbf') else b'')+patch(text,items,changes).encode();after=self.parse(result,cfg)
  if [u.key for u in after.units]!=[u.key for u in document.units] or any(u.source!=changes.get(old.key,old.source) for old,u in zip(document.units,after.units)):fail('projection','Subtitle literal identities changed')
  return result
