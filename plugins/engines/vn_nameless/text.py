# SPDX-License-Identifier: GPL-3.0-only
"""English TextAsset spans. Keep game IDs, timestamps and page breaks intact."""
import struct,re
from collections.abc import Mapping
from scriptneko.sdk import Document, Unit, FormatError

CFG={'variant':'nameless-en-v9'}
OWNERS={'lance':'Lance','yeonho':'Yeonho','red':'Red','tei':'Tei','yuri':'Yuri',
        'sion':'Zion','sinbi':'Shinbi','yujin':'Yujin','hobin':'Hobin','soi':'Soi'}
UI={'RouteSelect','Game','Title','Save','Option','Script','Item','charName','memory','Memory'}
BOOK=re.compile(r'(lance|yeonho|yuri|red|tei)[123]Eng|(sion|sinbi|yujin|hobin|soi)Eng')

def check(ok,why):
    if not ok: raise FormatError('nameless',why)

def unpack(b):
    check(type(b)is bytes and 12<=len(b)<=2**20,'Expected a bounded TextAsset')
    n,=struct.unpack_from('<I',b)
    off=(n+7)&~3
    check(0<n<=64 and off+4<len(b),'Bad name length')
    size,=struct.unpack_from('<I',b,off)
    end=off+4+size
    check(end<=len(b) and size and len(b)-end<24,'Unexpected script size')
    try:
        name=b[4:4+n].decode('ascii')
        body=b[off+4:end].decode('utf8')
    except UnicodeError as e:raise FormatError('nameless','Invalid UTF-8 data')from e
    check('\0' not in body and not any(b[end:(end+3)&~3]),'Unexpected control or padding')
    return name,body,b[:off],b[(end+3)&~3:]

class Tables:
    api_version=1
    version='1.0.0'
    format_id='vn_nameless:tables'
    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config)==CFG,'Select the Nameless EN tables')

    def parse(self,raw,config):
        self.validate_config(config)
        name,body,head,tail=unpack(raw)
        book=BOOK.fullmatch(name)
        owner=OWNERS[book[1] or book[2]] if book else None
        units=[]; spans=[]
        def add(a,b,group,forbidden):
            t=body[a:b]
            a+=len(t)-len(t.lstrip())
            b-=len(t)-len(t.rstrip())
            if b<=a:return
            units.append(Unit(f'{group}-{len(units):04d}',body[a:b],speaker=owner,order=len(units)))
            spans.append((a,b,forbidden))
        ui=name=='ENG' and body.lstrip('\ufeff').startswith('now\\')
        for rec in re.finditer(r'[^\r\n]+',body):
            s=rec[0].lstrip('\ufeff')
            if not s.strip():continue
            end=rec.end(); start=end-len(s)
            if name=='quizENG':
                match=re.fullmatch(r'(.+):(?:true|false)\s*',s)
                check(match,'Unexpected quiz control')
                add(start,start+match.end(1),'quiz',':')
            elif name=='messageListENG':
                if s.strip()=='0;line':continue
                match=re.fullmatch(r'\d+;\([^)]*\)\\?(.+)',s)
                check(match,'Unexpected message ID')
                add(start+match.start(1),end,'message','\\;')
            elif ui:
                key,sep,text=s.partition('\\')
                check(sep and key and text,'Invalid UI row')
                group=key.partition(':')[0]
                if group in UI:add(end-len(text),end,group,'\\')
            elif name=='ENG':
                match=re.fullmatch(r'[A-Za-z0-9]+:(.+)',s)
                check(match,'Invalid choice ID')
                add(start+match.start(1),end,'choice',':')
            elif name=='StatusEng':
                if s.strip()=='%':continue
                match=re.fullmatch(r'[a-z]+;([^:]+):([^:]+):(.+)',s)
                if match:
                    for i,key in enumerate(('name','line','status'),1):
                        add(start+match.start(i),start+match.end(i),key,';:%')
                else:add(start,end,'status',';:%')
            elif name=='diaryEng' or book:
                if s.strip()=='%':continue
                match=re.match(r'\d+;[\d/]*::',s)
                add(start+(match.end() if match else 0),end,'journal' if book else 'diary',';%')
            else:raise FormatError('nameless','Unexpected TextAsset')
        check(0<len(units)<=10000,'Unexpected table size')
        return Document(self.format_id,raw,tuple(units),tuple(spans))

    def render(self,document,translations,config):
        check(type(document)is Document and isinstance(translations,Mapping),'Invalid text snapshot')
        doc=self.parse(document.raw,config)
        check(doc==document and doc.state==document.state and set(translations)<={u.key for u in doc.units},'Unknown translation key or changed snapshot')
        name,body,head,tail=unpack(doc.raw)
        parts=[];pos=0;vals=[]
        for unit,(a,b,blocked) in zip(doc.units,doc.state):
            value=translations.get(unit.key,unit.source)
            if value!=unit.source:
                check(type(value)is str and 0<len(value)<=4096 and value.strip()==value and value.isprintable()
                      and not set(value)&set(blocked) and '::' not in value,'Retain all native controls and line boundaries')
            parts.extend((body[pos:a],value))
            vals.append(value);pos=b
        parts.append(body[pos:])
        data=''.join(parts).encode('utf8')
        out=head+struct.pack('<I',len(data))+data+bytes(-len(data)%4)+tail
        check(vals==[u.source for u in self.parse(out,config).units],'A field changed on re-read')
        return out
