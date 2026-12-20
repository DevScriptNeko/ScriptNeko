# SPDX-License-Identifier: GPL-3.0-only
"""Utage 37-sheet English scenario, chapter UI and direct speaker identities."""
import re
import struct
from dataclasses import dataclass
from scriptneko.sdk import Document, Unit, FormatError
from plugins.vn_unity_container.tina_book import BookReader, utf16_length
from plugins.vn_unity_container.freeze import configuration, mapping

ID = 'vn_hungry_lamb:english'
CAP = 32 * 1024**2
U32 = struct.Struct('<I')
TOKENS = re.compile(r'<[^<>\n]*>|[<>]|\{[0-9]+\}|[{}]|\\[\s\S]?|\r|\n|%')
ANONYMOUS = '\uff1f'*3

def require(test):
    if not test:
        raise FormatError('variant', 'Expected the exact English Utage tables and original control tokens')

@dataclass(frozen=True)
class Field:
    key: str
    cell: object
    length_at: int
    original_total: int
    speaker: str | None

def chapter(raw):
    require(type(raw) is bytes and 1024<=len(raw)<=1024**2)
    require(struct.unpack_from('<iqIiq',raw)==(0,0,1,1,1316))
    rd=BookReader(raw)
    require(rd.string().text=='Boot.chapter' and rd.number()==0 and rd.number()==1)
    require(struct.unpack('<iq',rd.take(12))==(0,1282) and rd.number()==12)
    values={}
    fields=[]
    for grid in range(12):
        rows=[]
        for _ in range(rd.count(600)):
            row=rd.number()
            cells=rd.cells()
            empty,comment=rd.flag(),rd.flag()
            if grid==11 and not empty and not comment:
                rows.append((row,cells))
        name=rd.string().text
        kind=rd.number()
        at=rd.position
        count,head=rd.number(),rd.number()
        if grid!=11:
            continue
        require(name.endswith(':Localize') and kind==1 and head==0 and rows and rows[0][0]==0)
        require(tuple(c.text for c in rows[0][1][:4])==('le','SC','TC','English'))
        for i,cells in rows[1:]:
            require(len(cells)==26)
            if not cells[3].text.strip():
                continue
            key=cells[0].text
            require(key and (key not in values or values[key]==cells[3].text))
            values[key]=cells[3].text
            fields.append(Field(f'localize-{i:04}',cells[3],at,count,None))
    require(rd.position==len(raw) and len(fields)==234 and len(values)==233)
    return fields,values

def separate(raw):
    require(type(raw) is bytes and 4<=len(raw)<=CAP)
    n=U32.unpack_from(raw)[0]
    require(n<=1024**2 and 4+n<len(raw))
    return raw[4:4+n],raw[4+n:]

def book(raw):
    table,script=separate(raw)
    _,names=chapter(table)
    require(len(script)>64 and struct.unpack_from('<iqIiq',script)==(0,0,1,1,1722))
    rd=BookReader(script)
    require(rd.string().text=='Starveling.book' and rd.number()==0 and rd.number()==37)
    fields=[]
    for sheet in range(37):
        active=[]
        total=0
        for seq in range(rd.count(2000)):
            i=rd.number()
            cells=rd.cells()
            empty,comment=rd.flag(),rd.flag()
            total+=sum(utf16_length(c.text) for c in cells)
            if not seq:
                require(i==0 and [cells[k].text for k in (1,2,9,11,15) if k<len(cells)]==['Command','Arg1','Text','Voice','English'])
                continue
            if empty or comment:
                continue
            require(len(cells)>15)
            if not cells[15].text.strip():
                if cells[9].text:
                    require(cells[1].text=='ScreenText' and cells[9].text in names)
                continue
            who=None
            cmd=cells[1].text
            require(cmd in ('','Selection','StopAmbience','CharacterOff','Se'))
            role=cells[2].text
            if not cmd and role:
                who=role if role==ANONYMOUS else names.get(role)
                require(who and len(who)<=120 and who.isprintable())
            active.append((f'book-{sheet:02}-{i:04}',cells[15],who))
        name=rd.string().text
        require(name.startswith('Assets/Starveling/Starveling.xls:') and rd.number()==1)
        at=rd.position
        require(rd.number()==total and rd.take(12)==bytes(12))
        fields.extend(Field(k,c,at,total,who) for k,c,who in active)
    require(rd.position==len(script) and len(fields)==12621 and sum(bool(f.speaker) for f in fields)==4215)
    return fields

def pack(value):
    try:
        body=value.encode('utf8')
    except UnicodeError as exc:
        raise FormatError('encoding','Invalid UTF-8 target') from exc
    return U32.pack(len(body))+body+bytes((-len(body))%4)

class English:
    api_version=1
    format_id=ID
    version='1.0.0'
    def validate_config(self,config):
        try:
            cfg=dict(configuration(config))
        except ValueError as exc:
            raise FormatError('config','Select an English Utage document') from exc
        require(cfg in ({'member':'chapter'},{'member':'book'}))

    def parse(self,raw,config):
        self.validate_config(config)
        fields=book(raw) if config['member']=='book' else chapter(raw)[0]
        require(len(fields)==len(set(f.key for f in fields)))
        units=tuple(Unit(f.key,f.cell.text,speaker=f.speaker,order=n) for n,f in enumerate(fields))
        return Document(ID,raw,units,tuple(fields))

    def render(self,document,translations,config):
        require(type(document) is Document)
        fresh=self.parse(document.raw,config)
        require(fresh==document)
        try:
            targets=mapping(translations,13000)
        except ValueError as exc:
            raise FormatError('targets','Unexpected translation map') from exc
        require(set(targets)<={u.key for u in fresh.units})
        tail=0
        if config['member']=='book':
            tail=4+U32.unpack_from(document.raw)[0]
        edits=[]
        lengths={}
        size=len(document.raw)
        for f in fresh.state:
            text=f.cell.text
            value=targets.get(f.key,text)
            if value==text:
                continue
            require(type(value) is str and value.strip() and len(value)<=8192)
            require(all(ch in '\r\n' or ord(ch)>=32 and ord(ch)!=127 for ch in value))
            require(TOKENS.findall(value)==TOKENS.findall(text))
            encoded=pack(value)
            size+=len(encoded)-(f.cell.end-f.cell.start)
            require(size<=CAP)
            edits.append((tail+f.cell.start,tail+f.cell.end,encoded))
            at=tail+f.length_at
            lengths[at]=lengths.get(at,f.original_total)+utf16_length(value)-utf16_length(text)
        if not edits:
            return document.raw
        # The chapter sheet stores an import-time surplus. Preserve that surplus
        # and update only the UTF-16 delta of the changed English cells.
        edits.extend((k,k+4,U32.pack(v)) for k,v in lengths.items())
        output=bytearray()
        at=0
        for a,b,patch in sorted(edits):
            require(at<=a<b<=len(document.raw))
            output.extend(document.raw[at:a]);output.extend(patch)
            at=b
        output.extend(document.raw[at:])
        result=bytes(output)
        check=self.parse(result,config)
        require([(u.key,u.source,u.speaker) for u in check.units]==
                [(u.key,targets.get(u.key,u.source),u.speaker) for u in document.units])
        return result
