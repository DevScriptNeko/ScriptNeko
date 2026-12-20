# SPDX-License-Identifier: GPL-3.0-only
"""Exact English story and choices, Steam Windows 4483830."""
import json, re, struct
from hashlib import sha256
from collections.abc import Mapping
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, Unit, FormatError, GameAssetError
from plugins.vn_tempest.plugin import read, emit, need, dump, MiB, CFG, _aliases, _size, same
if __package__:
    from .bindings import PLAN, NAMES, BASE_HASH
else:
    from bindings import PLAN, NAMES, BASE_HASH
NS="vn_tempest_en:"
LOCKED=frozenset((11781,13836,39703))
TOKENS=re.compile(r'#+|@(?:c[01]|f|ss)?|%[A-Z_]+%|\[[^\]\n]+\]|<[^<>\n]+>|\{[^{}]*\}|\\[nrt]|[\r\n{}<>]')
class Text:
    version='1.0.0'
    api_version=1
    format_id=NS+'english'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CFG:
            raise FormatError('config','Select exact Tempest English text')

    def parse(self,raw,config):
        self.validate_config(config)
        try:
            if type(raw) is not bytes or len(raw)>48*MiB:raise ValueError
            rows=json.loads(raw)
            if not isinstance(rows,list) or not 1<=len(rows)<=50000:raise ValueError
            units=[]
            for i,(tag,speaker,text) in enumerate(rows):
                if not (isinstance(tag,str) and tag.isascii() and isinstance(text,str) and text.strip()
                        and (speaker is None or isinstance(speaker,str))):raise ValueError
                units.append(Unit(f'{tag}-{i:06d}',text,speaker=speaker,order=i))
        except (ValueError,TypeError,RecursionError) as error:
            raise FormatError('layout','Malformed projected text') from error
        return Document(self.format_id,raw,tuple(units),sha256(raw).digest())

    def render(self,document,translations,config):
        base=self.parse(document.raw,config)
        if base!=document or base.state!=document.state or not translations.keys()<={a.key for a in base.units}:
            raise FormatError('snapshot','Text identity changed')
        rows=json.loads(document.raw)
        for row,item in zip(rows,base.units,strict=True):
            text=translations.get(item.key,item.source)
            if text==item.source:continue
            if row[0]=='protected':
                raise FormatError('control','Preserve global UI and control literals shared with other systems')
            if (not isinstance(text,str) or not text.strip() or '\0' in text or len(text.encode('utf8'))>65536
                    or TOKENS.findall(text)!=TOKENS.findall(item.source)):
                raise FormatError('control','Preserve control sequences and bounded nonempty text')
            row[2]=text
        return dump(rows)


def projected(rows,raw):
    if raw is None:return rows
    doc=Text().parse(dump(rows),CFG)
    edited=Text().parse(raw,CFG)
    need(len(doc.units)==len(edited.units))
    repl={a.key:b.source for a,b in zip(doc.units,edited.units,strict=True) if a.source!=b.source}
    need(Text().render(doc,repl,CFG)==raw)
    return json.loads(raw)



def meta_data(data):
    need(16840404<=len(data)<=32*MiB)
    magic,v,offset,size,n,at,amount,items=struct.unpack_from('<8I',data)
    need((magic,v,offset,size,n,items)==(0xfab11baf,39,380,326628,81657,81656))
    need((at==327008 and amount==4851231 and len(data)==16840404) or
         (at==16840404 and amount==len(data)-at))
    offsets=struct.unpack_from('<81657I',data,offset)
    need(offsets[0]==0 and offsets[-1]==amount)
    need(all(a<=b for a,b in zip(offsets,offsets[1:])))
    words=[data[at+a:at+b] for a,b in zip(offsets,offsets[1:])]
    # Stable original speaker labels survive updates to a name used as a choice.
    need(sha256(data[327008:16840404]).hexdigest()==BASE_HASH)
    rows=[]
    for position,roles,tag in PLAN:
        if tag=='shared':
            speaker='Shared CMsg '+'/'.join(str(r) if r!=-1 else 'narration' for r in roles)
        elif tag in ('named','role'):
            role,=roles
            start,end=NAMES[role]
            speaker=data[start:end].decode('utf8') if tag=='named' else f'CMsg {role}'
        else:
            speaker=None
        rows.append(['protected' if position in LOCKED else tag,speaker,words[position].decode('utf8')])
    return words,rows,dump(rows)

class Literals:
    codec_id=NS+'literals'
    version='1.0.0'
    api_version=1
    can_write=True

    def validate_config(self,config):
        need(isinstance(config,Mapping) and dict(config)==CFG)

    def inspect(self,src,config):
        self.validate_config(config)
        need(_size(src)<=32*MiB)
        x=read(src,0,_size(src))
        _,_,raw=meta_data(x)
        return ArchiveIndex(self.codec_id,(ArchiveMember('en','en/literals.txt',len(raw),sha256(raw).digest()),),sha256(x).digest())

    def read_member(self,src,index,key,output,config):
        need(not _aliases(src,output) and key=='en' and same(self.inspect(src,config),index))
        emit(output,meta_data(read(src,0,_size(src)))[2])

    def rebuild(self,src,index,replacements,output,config):
        need(not _aliases(src,output) and set(replacements)<={'en'} and same(self.inspect(src,config),index))
        origin=read(src,0,_size(src))
        if not replacements:
            emit(output,origin)
            return
        body=replacements['en']
        need(not _aliases(output,body))
        words,rows,before=meta_data(origin)
        edit=read(body,0,_size(body))
        if edit==before:
            emit(output,origin)
            return
        updated=projected(rows,edit)
        for (i,_,_),row in zip(PLAN,updated,strict=True):
            words[i]=row[2].encode()
        # Preserve every existing section at its original physical offset.
        # Only the literal offset vector and literal-data header are mutable.
        out=bytearray(origin[:16840404])
        addr=len(out)
        for i,word in enumerate(words):
            struct.pack_into('<I',out,380+i*4,len(out)-addr)
            out.extend(word)
        struct.pack_into('<I',out,380+len(words)*4,len(out)-addr)
        struct.pack_into('<II',out,20,addr,len(out)-addr)
        check=bytes(out)
        verify,_,raw=meta_data(check)
        need(verify==words and raw==edit and check[327008:addr]==origin[327008:addr])
        emit(output,check)


def setup(context):
    context.register_archive_codec(Literals())
    context.register_format(Text())
