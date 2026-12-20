# SPDX-License-Identifier: GPL-3.0-only
"""Experimental, standalone bounded MessagePack map/LZ4 reader; not installed."""
import unicodedata
from hashlib import sha256

LIMIT=1024*1024
class Refused(ValueError): pass

class Reader:
 def __init__(self, data): self.data=data;self.pos=0
 def take(self,n):
  if type(n) is not int or n<0 or n>len(self.data)-self.pos: raise Refused('bounds')
  p=self.pos;self.pos+=n;return self.data[p:self.pos]
 def integer(self,n):return int.from_bytes(self.take(n),'big')
 def marker(self):return self.integer(1)
 def size(self,m,small,start,end,long):
  if start<=m<=end:return m-small
  if m in long:return self.integer(long[m])
  raise Refused('marker')
 def string(self):
  m=self.marker();n=self.size(m,0xa0,0xa0,0xbf,{0xd9:1,0xda:2,0xdb:4})
  if n>65536:raise Refused('string limit')
  try:return self.take(n).decode('utf8','strict')
  except UnicodeError as e:raise Refused('utf8') from e
 def unsigned(self):
  m=self.marker()
  if m<128:return m
  if m in (0xcc,0xcd,0xce):return self.integer({0xcc:1,0xcd:2,0xce:4}[m])
  raise Refused('unsigned')
 def bin(self):
  m=self.marker()
  if m not in (0xc4,0xc5,0xc6):raise Refused('bin')
  n=self.integer({0xc4:1,0xc5:2,0xc6:4}[m])
  return self.take(n)

def inflate(data,expected):
 if type(expected) is not int or not 1<=expected<=LIMIT:raise Refused('uncompressed limit')
 r=Reader(data);out=bytearray()
 def extension(n):
  if n==15:
   while True:
    x=r.marker();n+=x
    if n>expected:raise Refused('length')
    if x!=255:break
  return n
 while r.pos<len(data):
  token=r.marker();n=extension(token>>4)
  if len(out)+n>expected:raise Refused('literal limit')
  out.extend(r.take(n))
  if r.pos==len(data):break
  offset=int.from_bytes(r.take(2),'little')
  if offset==0 or offset>len(out):raise Refused('offset')
  match=extension(token&15)+4
  if len(out)+match>expected:raise Refused('match limit')
  # Copy bounded spans instead of invoking Python once per decoded byte.
  # A fresh trailing window on each band retains overlap phase exactly.
  while match:
   take=min(match,65536);start=len(out)-offset
   if take<=offset:out.extend(out[start:start+take])
   else:
    pattern=bytes(out[start:])
    out.extend((pattern*(take//offset+1))[:take])
   match-=take
 if len(out)!=expected:raise Refused('size')
 return bytes(out)

def unpack(raw):
 if type(raw) is not bytes or not 1<=len(raw)<=LIMIT:raise Refused('raw limit')
 r=Reader(raw);marker=r.marker()
 if 0x80<=marker<=0x8f or marker in (0xde,0xdf):return raw
 if not 0x92<=marker<=0x9f:raise Refused('wrapper')
 n=marker-0x90;ext=r.marker()
 if ext==0xc7:extlen=r.integer(1)
 elif ext in (0xd4,0xd5,0xd6,0xd7,0xd8):extlen={0xd4:1,0xd5:2,0xd6:4,0xd7:8,0xd8:16}[ext]
 else:raise Refused('ext')
 if r.marker()!=98:raise Refused('ext type')
 extread=Reader(r.take(extlen));sizes=[]
 while extread.pos<len(extread.data):sizes.append(extread.unsigned())
 if len(sizes)!=n-1 or sum(sizes)>LIMIT:raise Refused('chunks')
 parts=[inflate(r.bin(),size) for size in sizes]
 if r.pos!=len(raw):raise Refused('trailing')
 return b''.join(parts)

def read_map(data):
 r=Reader(data);m=r.marker();n=r.size(m,0x80,0x80,0x8f,{0xde:2,0xdf:4})
 if n>10000:raise Refused('map limit')
 rows=[];keys=set()
 for _ in range(n):
  k=r.string();a=r.pos;v=r.string();b=r.pos
  if not k or k in keys:raise Refused('duplicate or blank key')
  keys.add(k);rows.append((k,v,a,b))
 if r.pos!=len(data):raise Refused('trailing map')
 return rows

def linebreaks(value):
 if type(value) is not str:return None
 out=[];i=0
 while i<len(value):
  if value[i]=='\r':return None
  elif value[i]=='\n':out.append('\n');i+=1
  else:i+=1
  if len(out)>64:return None
 return tuple(out)

def plain(value,allow_lines=False):
 if type(allow_lines) is not bool or type(value) is not str or not 0<len(value)<=4096 or not value.strip():return False
 if any(c in value for c in '[]{}%$@#|^~_\\<>'):return False
 breaks=linebreaks(value)
 if breaks is None or (breaks and not allow_lines):return False
 return not any(unicodedata.category(c) in ('Cc','Cf','Cs','Zl','Zp') and not (allow_lines and c in '\r\n') for c in value)

def string(value):
 b=value.encode('utf8','strict');n=len(b)
 if n<32:return bytes([0xa0+n])+b
 if n<256:return b'\xd9'+bytes([n])+b
 if n<=65535:return b'\xda'+n.to_bytes(2,'big')+b
 raise Refused('target limit')

def literal(data):
 n=len(data);prefix=bytearray([min(n,15)<<4])
 if n>=15:
  remaining=n-15
  while remaining>=255:prefix.append(255);remaining-=255
  prefix.append(remaining)
 return bytes(prefix)+data

def pack_literal(data):
 if not 5<=len(data)<=LIMIT:raise Refused('size')
 # One block, uint32 uncompressed length as MessagePack extension 98.
 ext=b'\xce'+len(data).to_bytes(4,'big');block=literal(data)
 return b'\x92\xc7'+bytes([len(ext),98])+ext+b'\xc6'+len(block).to_bytes(4,'big')+block

def edit(raw,targets,allow_lines=False):
 if type(targets) is not dict:raise Refused('targets')
 inner=unpack(raw);rows=read_map(inner);lookup={k:v for k,v,_,_ in rows}
 for k,v in targets.items():
  if type(k) is not str or k not in lookup or not plain(lookup[k],allow_lines) or not plain(v,allow_lines) or linebreaks(lookup[k])!=linebreaks(v):raise Refused('unsafe edit')
 if all(v==lookup[k] for k,v in targets.items()):return raw
 pieces=[];pos=0
 for k,v,a,b in rows:
  if k in targets and targets[k]!=v:
   pieces.extend((inner[pos:a],string(targets[k])));pos=b
 pieces.append(inner[pos:]);out=b''.join(pieces)
 if len(out)>LIMIT:raise Refused('result limit')
 verified=read_map(out)
 if [(k,v) for k,v,_,_ in verified]!=[(k,targets.get(k,v)) for k,v,_,_ in rows]:raise Refused('verification')
 result=pack_literal(out)
 if unpack(result)!=out:raise Refused('roundtrip')
 return result
