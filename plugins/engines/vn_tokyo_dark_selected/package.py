# SPDX-License-Identifier: GPL-3.0-only
"""Exact three-input Construct2/XML experiment; no game code is executed."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import UnsupportedOperation
import os
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex,ArchiveMember,Cancellation,FormatError,GameAssetError,NativePackageContext
from .selector import derive,Refusal
from .selected_format import DISPLAY_VARIANT as FORMAT_DISPLAY_VARIANT,SelectedXML,VARIANT as FORMAT_VARIANT,wrap,unwrap
from .selected_format import MULTILINE_VARIANT as FORMAT_MULTILINE_VARIANT
from .selected_format import LEADING_TEXT_VARIANT as FORMAT_LEADING_TEXT_VARIANT
from .selected_format import SCENE_SYMBOL_VARIANT as FORMAT_SCENE_SYMBOL_VARIANT
from .selected_format import EXACT_NAMES_VARIANT as FORMAT_EXACT_NAMES_VARIANT
from .selected_format import TV_CHOICE_VARIANT as FORMAT_TV_CHOICE_VARIANT
from .selected_format import CREDIT_SYMBOL_VARIANT as FORMAT_CREDIT_SYMBOL_VARIANT

CID='vn_tokyo_dark_selected:package'
VARIANT='tokyo-dark-construct2-pinned-v1'
LINKED_VARIANT='tokyo-dark-construct2-linked-v1'
DISPLAY_VARIANT='tokyo-dark-construct2-display-v1'
MULTILINE_VARIANT='tokyo-dark-construct2-multiline-v1'
LEADING_TEXT_VARIANT='tokyo-dark-construct2-leading-text-v1'
SCENE_SYMBOL_VARIANT='tokyo-dark-construct2-scene-symbols-v1'
EXACT_NAMES_VARIANT='tokyo-dark-construct2-exact-names-v1'
TV_CHOICE_VARIANT='tokyo-dark-construct2-tv-choice-v1'
CREDIT_SYMBOL_VARIANT='tokyo-dark-construct2-credit-symbols-v1'
LATER_VARIANTS=(TV_CHOICE_VARIANT,CREDIT_SYMBOL_VARIANT)
FORMAT_VARIANTS={VARIANT:FORMAT_VARIANT,LINKED_VARIANT:FORMAT_VARIANT,
                 DISPLAY_VARIANT:FORMAT_DISPLAY_VARIANT,MULTILINE_VARIANT:FORMAT_MULTILINE_VARIANT,
                 LEADING_TEXT_VARIANT:FORMAT_LEADING_TEXT_VARIANT,
                 SCENE_SYMBOL_VARIANT:FORMAT_SCENE_SYMBOL_VARIANT,EXACT_NAMES_VARIANT:FORMAT_EXACT_NAMES_VARIANT,
                 TV_CHOICE_VARIANT:FORMAT_TV_CHOICE_VARIANT,CREDIT_SYMBOL_VARIANT:FORMAT_CREDIT_SYMBOL_VARIANT}
DATA='package.nw/data.js';RUNTIME='package.nw/c2runtime.js'
DATA_SHA='d7f84a1b27a954266a0e8e094cd1adcdfe28dc6448d711e13b7485bd7aaad1a1'
RUNTIME_SHA='c159d8610b96c25d76ac752acd5466aba8814083cec3690dc71866f8474a9fcc'
LIMITS={DATA:16*1024**2,RUNTIME:2*1024**2}
MAX_XML=8*1024**2;CHUNK=65536

def fail(code,message):raise GameAssetError(code,message)

def config(value):
 if type(value) is not dict or set(value)!={'variant','language'} or type(value['variant']) is not str or value['variant'] not in FORMAT_VARIANTS or type(value['language']) is not str or value['language'] not in ('english','japanese'):
  fail('config','Exact supported Construct2 build and language required')
 return dict(value)

def format_config(cfg):
 return {'variant':FORMAT_VARIANTS[cfg['variant']]}

def members(value,max_size):
 if not isinstance(value,Mapping):fail('mapping','Package requires a bounded mapping')
 try:
  size=len(value)
  if not 0<=size<=max_size:fail('limit','Package mapping count exceeds bound')
  result={}
  for pair in value.items():
   if type(pair) not in (tuple,list) or len(pair)!=2 or len(result)>=size or type(pair[0]) is not str or pair[0] in result:fail('mapping','Package mapping changed')
   result[pair[0]]=pair[1]
  if len(result)!=size or len(value)!=size:fail('mapping','Package mapping changed')
  return result
 except GameAssetError:raise
 except Exception as error:raise GameAssetError('mapping','Cannot capture package mapping') from error

def aliases(a,b):
 if a is b:return True
 try:fa,fb=a.fileno(),b.fileno()
 except (AttributeError,UnsupportedOperation):return False
 except (OSError,TypeError,ValueError) as error:raise GameAssetError('stream','Cannot verify stream identity') from error
 if type(fa) is not int or type(fb) is not int or min(fa,fb)<0:fail('stream','Invalid stream identity')
 try:sa,sb=os.fstat(fa),os.fstat(fb)
 except OSError as error:raise GameAssetError('stream','Cannot check source identity') from error
 return fa==fb or bool(sa.st_ino and sb.st_ino and (sa.st_dev,sa.st_ino)==(sb.st_dev,sb.st_ino))

@dataclass(frozen=True,slots=True)
class Snapshot:
 language:str
 xml_sha256:bytes
 xml_size:int
 virtual_sha256:bytes
 virtual_size:int

def index_shape(index):
 try:
  if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id!=CID
      or type(index.api_version) is not int or index.api_version!=1 or type(index.members) is not tuple
      or len(index.members)!=1 or type(index.state) is not Snapshot):fail('index','Foreign virtual package snapshot')
  state=index.state;member=index.members[0]
  if (type(state.language) is not str or state.language not in ('english','japanese')
      or type(state.xml_sha256) is not bytes or len(state.xml_sha256)!=32
      or type(state.xml_size) is not int or not 1<=state.xml_size<=MAX_XML
      or type(state.virtual_sha256) is not bytes or len(state.virtual_sha256)!=32
      or type(state.virtual_size) is not int or not 1<=state.virtual_size<=MAX_XML+2*1024**2+32
      or type(member) is not ArchiveMember or type(member.key) is not str or member.key!='dialogue'
      or type(member.name) is not str or member.name!=f'package.nw/{state.language}.xml'
      or type(member.size) is not int or member.size!=state.virtual_size or member.state is not None):
   fail('index','Virtual package primitive fields differ')
  table=object.__getattribute__(index,'_members_by_key')
  if type(table) is not MappingProxyType or set(table)!={'dialogue'} or table['dialogue'] is not member:
   fail('index','Virtual package lookup differs')
  return (state.language,state.xml_sha256,state.xml_size,state.virtual_sha256,state.virtual_size,member.key,member.name,member.size)
 except AttributeError as error:raise GameAssetError('index','Virtual package snapshot is incomplete') from error

class TokyoSelectedPackage:
 api_version=2;codec_id=CID;version='1.0.0';can_write=True
 def __init__(self,cancellation=None):self.cancellation=cancellation if cancellation is not None else Cancellation()
 def validate_config(self,value):config(value)
 def validate_context(self,value,*,context):
  config(value)
  if type(context) is not NativePackageContext:fail('context','Native package context required')
 def size(self,stream,maximum):
  try:
   saved=stream.tell();stream.seek(0,2);n=stream.tell();stream.seek(saved)
  except (AttributeError,OSError,TypeError,ValueError) as error:raise GameAssetError('stream','Seekable streams required') from error
  if type(n) is not int or not 0<=n<=maximum:fail('limit','Input size exceeds bound')
  return n
 def read(self,stream,maximum):
  size=self.size(stream,maximum);out=bytearray()
  while len(out)<size:
   self.cancellation.check();stream.seek(len(out));part=stream.read(min(CHUNK,size-len(out)))
   if type(part) is not bytes or not 0<len(part)<=min(CHUNK,size-len(out)):fail('stream','Short or invalid binary input')
   out.extend(part)
  if self.size(stream,maximum)!=size:fail('conflict','Source size changed')
  return bytes(out)
 def write(self,stream,raw):
  for offset in range(0,len(raw),CHUNK):
   self.cancellation.check();block=raw[offset:offset+CHUNK]
   written=stream.write(block)
   if type(written) is not int or written!=len(block):fail('stream','Incomplete binary output')
 def inputs(self,sources,value,context):
  cfg=config(value);self.validate_context(cfg,context=context);streams=members(sources,3)
  xml=f'package.nw/{cfg["language"]}.xml'
  if set(streams)!={DATA,RUNTIME,xml}:fail('sources','Expected both original loader files and exactly one language XML')
  values=list(streams.values())
  if any(aliases(a,b) for i,a in enumerate(values) for b in values[i+1:]):fail('stream','Package source streams must be distinct')
  return cfg,streams,xml
 def fresh(self,streams,cfg,xml):
  raw={name:self.read(stream,LIMITS.get(name,MAX_XML)) for name,stream in streams.items()}
  if sha256(raw[DATA]).hexdigest()!=DATA_SHA or sha256(raw[RUNTIME]).hexdigest()!=RUNTIME_SHA:fail('version','Construct2 loader bytes differ from qualified build')
  try:
   linked=cfg['variant']!=VARIANT
   result=derive(raw[DATA],expected_expressions=15557,cancellation=self.cancellation,with_speakers=linked,
                 with_display=format_config(cfg)['variant']!=FORMAT_VARIANT,
                 with_exact_names=cfg['variant']==EXACT_NAMES_VARIANT or cfg['variant'] in LATER_VARIANTS,
                 with_tv_choice=cfg['variant'] in LATER_VARIANTS)
   virtual=wrap(raw[xml],result[0],result[2] if linked else None)
   document=SelectedXML(self.cancellation).parse(virtual,format_config(cfg))
  except (Refusal,FormatError) as error:raise GameAssetError('format','Loader or XML falls outside the qualified subset') from error
  state=Snapshot(cfg['language'],sha256(raw[xml]).digest(),len(raw[xml]),sha256(virtual).digest(),len(virtual))
  index=ArchiveIndex(CID,(ArchiveMember('dialogue',xml,len(virtual)),),state)
  self.stable(streams,raw)
  return index,raw,virtual,document
 def stable(self,streams,raw):
  for name,stream in streams.items():
   if sha256(self.read(stream,LIMITS.get(name,MAX_XML))).digest()!=sha256(raw[name]).digest():fail('conflict','Package source changed')
 def inspect(self,sources,value,*,context):
  cfg,streams,xml=self.inputs(sources,value,context);return self.fresh(streams,cfg,xml)[0]
 def checked(self,streams,index,cfg,xml):
  signature=index_shape(index);fresh,raw,virtual,document=self.fresh(streams,cfg,xml)
  if signature!=index_shape(index) or signature!=index_shape(fresh):fail('conflict','Package snapshot changed')
  return signature,raw,virtual,document
 def read_member(self,sources,index,key,output,value,*,context):
  if type(key) is not str or key!='dialogue':fail('unknown_member','Unknown virtual member')
  cfg,streams,xml=self.inputs(sources,value,context);signature,raw,virtual,_=self.checked(streams,index,cfg,xml)
  if any(aliases(output,x) for x in streams.values()) or self.size(output,len(virtual))!=0:fail('stream','Member output must be separate and empty')
  self.write(output,virtual);self.stable(streams,raw)
  if signature!=index_shape(index):fail('conflict','Package snapshot changed during output')
 def rebuild(self,sources,index,replacements,outputs,value,*,context):
  cfg,streams,xml=self.inputs(sources,value,context);changes=members(replacements,1);targets=members(outputs,3)
  if set(targets)!=set(streams) or set(changes)-{'dialogue'}:fail('sources','Package outputs or replacements differ')
  all_streams=[*streams.values(),*targets.values(),*changes.values()]
  if any(aliases(a,b) for i,a in enumerate(all_streams) for b in all_streams[i+1:]):fail('stream','Package streams must be distinct')
  if any(self.size(stream,MAX_XML+2*1024**2)!=0 for stream in targets.values()):fail('stream','Package outputs must be empty')
  signature,raw,virtual,document=self.checked(streams,index,cfg,xml);edited=raw[xml]
  if changes:
   candidate=self.read(changes['dialogue'],MAX_XML+2*1024**2+32)
   if candidate!=self.read(changes['dialogue'],MAX_XML+2*1024**2+32):fail('conflict','Virtual replacement changed')
   fmt=SelectedXML(self.cancellation)
   try:
    target=fmt.parse(candidate,format_config(cfg))
    if [u.key for u in target.units]!=[u.key for u in document.units]:fail('opaque_change','Selected unit identities changed')
    translated={a.key:b.source for a,b in zip(document.units,target.units,strict=True) if a.source!=b.source}
    expected=fmt.render(document,translated,format_config(cfg))
    if candidate!=expected:fail('opaque_change','Replacement changed unapproved native bytes or selector proof')
    edited,_=unwrap(candidate)
   except FormatError as error:raise GameAssetError('format','Virtual replacement is invalid') from error
  self.stable(streams,raw)
  if signature!=index_shape(index):fail('conflict','Package snapshot changed')
  for name,output in targets.items():self.write(output,edited if name==xml else raw[name])
  self.stable(streams,raw)
  if signature!=index_shape(index):fail('conflict','Package snapshot changed during rebuild')
