# SPDX-License-Identifier: GPL-3.0-only
"""MT/GMD chapter pages and source-local English speaker table dependency."""
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import re
import struct
from scriptneko.sdk import ArchiveIndex,ArchiveMember,Document,Unit,FormatError,GameAssetError,NativePackageContext
from .archive import Arc7Codec,VARIANT as ARC
from .scenario import PlainGmd2,VARIANT as GMD,_controls,_editable,_ANGLE

ROOT='nativeDX11x64/archive/'
AC={'variant':ARC}
GC={'variant':GMD}
PREFIX=b'GAA-NAME\x00'
# All alternate operand pairs were matched to an E041 pair in the same game.
NAME=re.compile(r'<(?:E041|E260|E541|E521 [0-9]+ [0-9]+ [0-9]+) ([0-9]+) ([0-9]+)>')
PAGE='<PAGE>'


def need(ok):
    if not ok:
        raise GameAssetError('variant','Unexpected GAA chapter dependency or replacement')


def require(ok):
    if not ok:
        raise FormatError('variant','Invalid page, speaker metadata or inline controls')


def envelope(table):
    payload=json.dumps(table,separators=(',',':'),ensure_ascii=True).encode('ascii')
    need(0<len(payload)<=16384)
    return PREFIX+struct.pack('<I',len(payload))+payload


def split(raw):
    require(type(raw) is bytes and raw.startswith(PREFIX) and len(PREFIX)+4<len(raw)<17*1024**2)
    length,=struct.unpack_from('<I',raw,len(PREFIX))
    require(0<length<=16384)
    start=len(PREFIX)+4
    try:
        table=json.loads(raw[start:start+length])
    except (ValueError,UnicodeError,RecursionError):
        raise FormatError('variant','Invalid GAA metadata') from None
    require(type(table) is list and len(table) in (82,106) and
            all(type(t) is str and len(t)<=120 and t.isprintable() for t in table))
    return raw[:start+length],table,raw[start+length:]


def extract_names(raw,game):
    native=PlainGmd2().parse(raw,GC)
    labels,sections,size,_,name_len=struct.unpack_from('<5I',raw,20)
    need(labels==sections==(106 if game=='BB' else 82))
    slots=['']*sections
    for i in range(labels):
        section,_,_,_,offset,_=struct.unpack_from('<iIIIqq',raw,41+name_len+32*i)
        label=raw[native.state.start-size+offset:native.state.start].split(b'\0',1)[0]
        need(re.fullmatch(rb'NAME[0-9]{3}_[0-9]+',label) is not None)
    for unit in native.units:
        need(len(unit.source)<=120 and unit.source.isprintable() and not _controls(unit.source))
        slots[unit.order]=unit.source
    return slots


def pages(native,table):
    for unit in native.units:
        for i,page in enumerate(unit.source.split(PAGE)):
            controls=list(_ANGLE.finditer(page))
            begin=0
            for match in controls:
                if page[begin:match.start()].strip():
                    break
                begin=match.end()
            if not page[begin:].strip():
                continue
            end=len(page)
            for match in reversed(controls):
                if page[match.end():end].strip():
                    break
                end=match.start()
            name=None
            calls=list(NAME.finditer(page))
            if len(calls)==1 and calls[0].end()<=begin:
                idx=int(calls[0][2])
                require(idx<len(table))
                name=table[idx] or None
            yield unit.key,i,page[:begin],page[begin:end],page[end:],name


class Pages:
    format_id='vn_gaa_chronicles:pages'
    api_version=1
    version='1.0.0'

    def validate_config(self,c):
        require(isinstance(c,Mapping) and not c)

    def parse(self,raw,c):
        self.validate_config(c)
        _,table,gmd=split(raw)
        native=PlainGmd2().parse(gmd,GC)
        units=tuple(Unit(key=f'{key}-p{i}',source=text,speaker=speaker,order=order)
                    for order,(key,i,_,text,_,speaker) in enumerate(pages(native,table)))
        return Document(self.format_id,raw,units,sha256(raw).digest())

    def render(self,doc,translations,c):
        require(type(doc) is Document and isinstance(translations,Mapping))
        base=self.parse(doc.raw,c)
        require(base==doc and base.state==doc.state and set(translations)<={u.key for u in doc.units})
        if not translations:
            return base.raw
        prefix,table,gmd=split(doc.raw)
        codec=PlainGmd2()
        native=codec.parse(gmd,GC)
        groups={u.key:u.source.split(PAGE) for u in native.units}
        for key,i,left,text,right,_ in pages(native,table):
            replacement=translations.get(f'{key}-p{i}',text)
            require(type(replacement) is str and len(replacement)<=1024**2 and
                    _controls(replacement)==_controls(text) and _editable(replacement,_controls(text)))
            groups[key][i]=left+replacement+right
        result=prefix+codec.render(native,{k:PAGE.join(v) for k,v in groups.items()},GC)
        fresh=self.parse(result,c)
        require([(u.key,u.speaker,u.source) for u in fresh.units]==
                [(u.key,u.speaker,translations.get(u.key,u.source)) for u in doc.units])
        return result


def stream_bytes(stream):
    n=stream.seek(0,2)
    need(0<n<17*1024**2)
    stream.seek(0)
    return b''.join(stream.read(min(n-i,65536)) for i in range(0,n,65536))


class Chapters:
    api_version=2
    batch_read_api_version=1
    codec_id='vn_gaa_chronicles:chapters'
    version='1.0.0'
    can_write=True

    def validate_config(self,c):
        need(isinstance(c,Mapping) and set(c)=={'game'} and c['game'] in ('BB','GO'))

    def validate_context(self,c,*,context):
        self.validate_config(c)
        need(type(context) is NativePackageContext and context.source_locale=='en')

    def snapshot(self,sources,c,context):
        self.validate_context(c,context=context)
        game=c['game']
        paths=[ROOT+game+'/'+stem+'_eng.arc' for stem in ('msg_title','sce00','sce01','sce02','sce03','sce04')]
        need(set(paths)==set(sources))
        codec=Arc7Codec()
        banks={p:codec.inspect(sources[p],AC) for p in paths}
        names=[m for m in banks[paths[0]].members if m.name==game+'/msg/name_eng.242bb29a']
        need(len(names)==1)
        stream=BytesIO()
        codec.read_member(sources[paths[0]],banks[paths[0]],names[0].key,stream,AC)
        prefix=envelope(extract_names(stream.getvalue(),game))
        members=[]
        lookup={}
        for i,p in enumerate(paths):
            for m in banks[p].members:
                if not m.name.endswith('.242bb29a') or m.name.endswith('/name_eng.242bb29a'):
                    continue
                need(not i or '/script/output/' in m.name)
                key=f'a{i}-{m.key}'
                member_name=f'arc{i}/'+m.name+('.story' if i else '.gmd')
                members.append(ArchiveMember(key,member_name,m.size+(len(prefix) if i else 0)))
                lookup[key]=(p,m.key,bool(i))
        state=tuple(sha256(index.state.directory).digest() for index in banks.values())+(sha256(prefix).digest(),)
        return ArchiveIndex(self.codec_id,tuple(members),state),banks,prefix,lookup

    def inspect(self,sources,c,*,context):
        return self.snapshot(sources,c,context)[0]

    def read_members(self,sources,index,keys,open_output,c,*,context):
        fresh,banks,prefix,lookup=self.snapshot(sources,c,context)
        need(fresh==index and fresh.state==index.state and len(keys)==len(set(keys)) and set(keys)<=set(lookup))
        codec=Arc7Codec()
        for key in keys:
            path,n,story=lookup[key]
            with open_output(key) as out:
                need(out.seek(0,2)==0 and not any(out is s for s in sources.values()))
                if story:
                    need(out.write(prefix)==len(prefix))
                codec._decode(sources[path],banks[path].state.by_key[n],out)

    def read_member(self,sources,index,key,output,c,*,context):
        @contextmanager
        def target(_):
            yield output
        self.read_members(sources,index,(key,),target,c,context=context)

    def rebuild(self,sources,index,replacements,outputs,c,*,context):
        fresh,banks,prefix,lookup=self.snapshot(sources,c,context)
        need(fresh==index and fresh.state==index.state and set(replacements)<=set(lookup) and set(outputs)==set(sources))
        streams=[*sources.values(),*replacements.values(),*outputs.values()]
        need(len({id(f) for f in streams})==len(streams))
        changes={path:{} for path in sources}
        codec=Arc7Codec()
        for key,stream in replacements.items():
            p,n,story=lookup[key]
            data=stream_bytes(stream)
            original=BytesIO()
            codec._decode(sources[p],banks[p].state.by_key[n],original)
            adapter,config=(Pages(),{}) if story else (PlainGmd2(),GC)
            source=(prefix if story else b'')+original.getvalue()
            if story:
                need(data.startswith(prefix))
            if data!=source:
                old=adapter.parse(source,config)
                new=adapter.parse(data,config)
                need([u.key for u in old.units]==[u.key for u in new.units])
                need(adapter.render(old,{u.key:u.source for u in new.units},config)==data)
                changes[p][n]=BytesIO(data[len(prefix):] if story else data)
        for path,idx in banks.items():
            codec.rebuild(sources[path],idx,changes[path],outputs[path],AC)
