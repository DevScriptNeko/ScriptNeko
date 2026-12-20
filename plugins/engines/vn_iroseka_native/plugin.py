# SPDX-License-Identifier: GPL-3.0-only
"""Inert English HCB projection for the pinned Steam release of Irotoridori.

The stock body is fingerprinted after masking *only* witnessed native pushes.
Relocated pushes are bounded and strictly ordered. No game code is executed.
Protocol references and licenses: plugins/engines/vn_fvp_plain/HCB_NATIVE_FACTS.md.
"""
from collections.abc import Mapping
from hashlib import sha256
from struct import Struct
import re
from scriptneko.sdk import Document, Unit, FormatError

ID='vn_iroseka_native:messages'
VARIANT='iroseka-2591380-en-v1'
U32=Struct('<I')
END=4881630
TAIL='5b5a404a88a929d8e47619be1c2f32d3102357f6df3886385bca768616a57187'
DIGEST='991256d9338fb2b4ec8aa56d9319229a4f439762882ad339c3ef85741fda1ca7'
NAMES={4:173,268:627,736:1037,1145:1350,1443:1724,1820:1978,2070:2232,
       2325:2710,2803:3117,3211:3323,3419:3435,3485:3536,3596:3655,
       3703:3767,3822:4043,4137:4196,4246:4303,4520:4580,4629:4799}
WIDTH=[1]*40
for k in (1,3,11,15,17,21,23):WIDTH[k]=3
for k in (2,6,7,10,13):WIDTH[k]=5
for k in (12,16,18,22,24):WIDTH[k]=2
SINKS={b'\x02'+U32.pack(250938):'message',b'\x02'+U32.pack(252987):'interface',
       b'\x02'+U32.pack(340608):'choice', b'\x03\x7b\0':'print'}
CONTROL=re.compile(r'[~%]')
FORBIDDEN=re.compile(r'[\x00-\x1f\x7f<>\[\]{}\\$@^|]')
def need(ok):
    if not ok: raise FormatError('variant','Unexpected Irotoridori HCB structure, control sequence or text extent')

def number(data,at):return U32.unpack_from(data,at)[0]

def push(data,pos,end):
    need(pos+3<=end and data[pos]==14)
    limit=pos+2+data[pos+1]
    need(pos+3<=limit<=end and data[limit-1]==0 and 0 not in data[pos+2:limit-1])
    return limit,data[pos+2:limit-1]

def local_name(data,site):
    after,label=push(data,site,END)
    need(data[after:after+6]==b'\x08\x02'+U32.pack(250360))
    return label.decode('ascii').strip()

def scan(data):
    need(type(data) is bytes and END+4<=len(data)<=24*1024**2)
    limit=number(data,0)
    need(END<=limit<=len(data)-4 and sha256(data[limit:]).hexdigest()==TAIL)
    body=bytearray(data[:END])
    U32.pack_into(body,0,END)
    rows=[]
    at=4
    extra=END
    prev=[]
    jumps={number(data,limit)}
    while at<END:
        op=data[at]
        need(op<40)
        stop=at+WIDTH[op]
        need(stop<=END)
        if op in (2,6,7) and number(data,at+1)<END:jumps.add(number(data,at+1))
        redirect=op==6 and number(data,at+1)>=END
        if redirect or op==14:
            if redirect:
                need(number(data,at+1)==extra)
                back,raw=push(data,extra,limit)
                need(back+5<=limit and data[back]==6)
                extra=back+5
                stop=number(data,back+1)
                need(at+5<=stop<=min(END,at+257) and not any(data[at+5:stop]))
            else:stop,raw=push(data,at,END)
            pos=stop
            while pos<stop+6 and pos<END and data[pos] in (8,9,12):
                pos+=WIDTH[data[pos]]
            kind=SINKS.get(data[pos:pos+5]) or SINKS.get(data[pos:pos+3])
            if kind and raw.strip():
                need(5<=stop-at<=257 and len(rows)<51209)
                text=raw.decode('cp932')
                need(text.encode('cp932')==raw and not FORBIDDEN.search(text))
                label=None
                if kind=='message' and prev and data[prev[-1]]==2:
                    func=number(data,prev[-1]+1)
                    label=NAMES.get(func)
                    if func==1129:label=NAMES[736]
                    if func==4349:
                        # Function argument -3 is the penultimate argument.
                        branch=data[prev[-3]:prev[-1]]
                        label={b'\x08\x08':4471,b'\x0c\x02\x08':4452}.get(branch)
                body[at:stop]=bytes(stop-at)
                rows.append((at,stop,text,label,kind))
            else:need(not redirect)
        prev=(prev+[at])[-4:]
        at=stop
    need(extra==limit and at==END and len(rows)==51209)
    signature=sha256(body)
    for start,stop,text,label,kind in rows:
        signature.update(U32.pack(start)+U32.pack(stop)+bytes(''.join(CONTROL.findall(text)),'ascii'))
    need(signature.hexdigest()==DIGEST)
    names={site:local_name(data,site) for site in set(NAMES.values())|{4452,4471}}
    units=tuple(Unit(f'{kind}-{start}',text,speaker=names.get(label) if start not in jumps else None,order=k)
        for k,(start,stop,text,label,kind) in enumerate(rows))
    return units,tuple((a,b) for a,b,*_ in rows)

class Messages:
    api_version=1
    format_id=ID
    version='1.0.0'
    @staticmethod
    def validate_config(config):
        need(isinstance(config,Mapping) and dict(config)=={'variant':VARIANT})
    def parse(self,raw,config):
        self.validate_config(config)
        try:units,state=scan(raw)
        except UnicodeError as e:raise FormatError('encoding','Expected round-trippable CP932 text') from e
        return Document(ID,raw,units,state)
    def render(self,document,translations,config):
        need(type(document) is Document and isinstance(translations,Mapping))
        base=self.parse(document.raw,config)
        need(base==document and set(translations)<={u.key for u in base.units})
        if not translations or all(translations.get(u.key,u.source)==u.source for u in base.units):return base.raw
        body=bytearray(base.raw[:END])
        expected=[]
        for unit,(at,stop) in zip(base.units,base.state,strict=True):
            text=translations.get(unit.key,unit.source)
            need(type(text) is str and 0<len(text)<=254 and text.strip() and not FORBIDDEN.search(text))
            need(CONTROL.findall(text)==CONTROL.findall(unit.source))
            expected.append(text)
            if text==unit.source and base.raw[at]==14:continue
            try:value=text.encode('cp932')
            except UnicodeError as e:raise FormatError('encoding','Expected CP932 text') from e
            need(1<=len(value)<=254 and value.decode('cp932')==text)
            push_op=bytes((14,len(value)+1))+value+b'\0'
            if len(push_op)==stop-at:body[at:stop]=push_op
            else:
                body[at:stop]=b'\x06'+U32.pack(len(body))+bytes(stop-at-5)
                body.extend(push_op+b'\x06'+U32.pack(stop))
        U32.pack_into(body,0,len(body))
        out=bytes(body)+base.raw[number(base.raw,0):]
        check=self.parse(out,config)
        need([u.source for u in check.units]==expected and [u.speaker for u in check.units]==[u.speaker for u in base.units])
        return out

def setup(context):context.register_format(Messages())

