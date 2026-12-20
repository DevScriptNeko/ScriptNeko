# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded editor for explicit one-line context/value records."""
from dataclasses import dataclass
import json,re,unicodedata
MAX_XML=1024*1024
MAX_ROWS=100000
MAX_VALUE=65536
URL=re.compile(r"(?i)(?:https?://|www\.)")
class InvalidXML(ValueError):pass
@dataclass(frozen=True)
class Row:
 key:str
 value:str
 start:int
 end:int

def plain(s):
 return (type(s) is str and 0<len(s)<=MAX_VALUE and bool(s.strip())
   and not any(c in s for c in '[]{}%$@#|^~_\\<>') and URL.search(s) is None
   and not any(unicodedata.category(c) in ('Cc','Cf','Zl','Zp','Cs') for c in s))

def parse(raw,language,check=lambda:None):
 if type(raw) is not bytes or not 0<len(raw)<=MAX_XML or type(language) is not str or language not in ('en','ja','zh-Hans','zh-Hant'):raise InvalidXML('invalid bounded input or language')
 try:raw.decode('utf-8','strict')
 except UnicodeError as e:raise InvalidXML('strict UTF-8 required') from e
 rows=[];contexts=set();pending=None;pos=0
 for ordinal,original in enumerate(raw.splitlines(keepends=True)):
  if ordinal%256==0:check()
  line=original.rstrip(b'\r\n'); stripped=line.strip();leading=len(line)-len(line.lstrip());prefix=pos+leading
  if not stripped or stripped.startswith(b'#'):
   if pending is not None:raise InvalidXML('context has no value')
  elif stripped.startswith(b'msgctxt '):
   if pending is not None:raise InvalidXML('duplicate context')
   fragment=stripped[8:].strip()
   try:context=json.loads(fragment.decode('utf-8'))
   except (ValueError,UnicodeError) as e:raise InvalidXML('invalid context') from e
   if type(context) is not str or re.fullmatch(r'[A-Za-z0-9_.-]{1,256}',context) is None or context in contexts:raise InvalidXML('invalid or duplicate context')
   contexts.add(context);pending=context
  elif stripped.startswith(b'msgstr '):
   if pending is None:raise InvalidXML('value without context')
   fragment=stripped[7:].strip();start=prefix+stripped.find(fragment);end=start+len(fragment)
   try:value=json.loads(fragment.decode('utf-8'))
   except (ValueError,UnicodeError) as e:raise InvalidXML('invalid value') from e
   if type(value) is not str or len(value)>MAX_VALUE:raise InvalidXML('invalid value type or bound')
   if plain(value):rows.append(Row(f'entry-{len(contexts):06d}',value,start,end))
   pending=None
  else:raise InvalidXML('unknown/multiline record')
  if len(contexts)>MAX_ROWS:raise InvalidXML('entry bound')
  pos+=len(original)
 check()
 if pending is not None or not contexts:raise InvalidXML('incomplete contextual file')
 return tuple(rows)

def render(raw,language,replacements,check=lambda:None):
 if type(replacements) is not dict or len(replacements)>MAX_ROWS:raise InvalidXML('invalid targets')
 targets=replacements.copy();before=parse(raw,language,check);known={r.key:r.value for r in before}
 for k,v in targets.items():
  if type(k) is not str or k not in known or not plain(v):raise InvalidXML('unknown key or unsafe value')
 pieces=[];pos=0;length=0
 for i,r in enumerate(before):
  if i%256==0:check()
  encoded=raw[r.start:r.end] if targets.get(r.key,r.value)==r.value else json.dumps(targets[r.key],ensure_ascii=False).encode('utf-8','strict')
  part=raw[pos:r.start]+encoded;length+=len(part)
  if length>MAX_XML:raise InvalidXML('output size')
  pieces.append(part);pos=r.end
 tail=raw[pos:];length+=len(tail)
 if length>MAX_XML:raise InvalidXML('output size')
 pieces.append(tail);out=b''.join(pieces);after=parse(out,language,check)
 if [(r.key,r.value) for r in after]!=[(r.key,targets.get(r.key,r.value)) for r in before]:raise InvalidXML('projection changed')
 return out
