# SPDX-License-Identifier: GPL-3.0-only
"""SA10 final text records and explicit, local print/line controls."""
import struct,re
from hashlib import sha256
from .roles import LABELS,CODES
from collections.abc import Mapping
from scriptneko.sdk import Document,Unit,FormatError
CFG={'variant':'nurse-en-sa10'}
BRACKETS=re.compile(r'\[([^\[\]]+)\]')
MAX=4*1024**2

def check(ok,why):
    if not ok:raise FormatError('sa10',why)

def split(raw,*,rain=False):
    magic = b"SR10" if rain else b"SA10"
    check(type(raw)is bytes and 64<=len(raw)<=MAX and raw[:4]==magic,'Expected a bounded '+magic.decode()+' file')
    h=struct.unpack_from('<16I',raw)
    check(h[1]==len(raw) and h[1]%16==0 and 64==h[4]<=h[4]+h[5]<=h[7]<=h[7]+h[8]<=h[10]
          <=h[10]+h[11]<=h[13] and h[13]%16==0 and 0<h[15]<=8192,'Unexpected section layout')
    start=h[13];end=start+h[14]
    check(end<=len(raw)<end+16 and not any(raw[end:]),'Unexpected suffix')
    values=[];p=start
    for _ in range(h[15]):
        check(p+2<=end,'Truncated string table')
        k=struct.unpack_from('<H',raw,p)[0]
        check(4<=k and not k%2 and p+k<=end,'Bad UTF-8 field extent')
        body,sep,pad=raw[p+2:p+k].partition(b'\0')
        check((rain or body) and sep and pad in (b'',b'\0'),'Unexpected field padding')
        try:field=body.decode('utf8')
        except UnicodeError as e:raise FormatError('encoding','Expected UTF-8 text')from e
        check(field.isprintable() or (rain and field=='\t'*4),'Invalid text control')
        values.append(field)
        p+=k
    check(p==end,'Unexpected string count')
    return raw[:start],raw[h[7]:h[7]+h[8]],values

def refs(code,count,*,rain=False):
    select = 120 if rain else 81
    # Work only on literal references in the static function area.
    # PUSH <u32>, PRINT is one field. PUSH x 4, SELECT is one choice group.
    found={}
    for pos in range(0,len(code)-7,2):
        op,key,fn=struct.unpack_from('<HIH',code,pos)
        if op!=1 or not 1<=key<=count:continue
        if fn==64:
            check(key not in found,'Repeated print ID')
            found[key]=(pos,False)
        elif fn==1 and pos+26<=len(code):
            b,v,c,w,d,x,end=struct.unpack_from('<HIHIHIH',code,pos+6)
            if (b,c,d,end)!=(1,1,1,select):continue
            if rain:
                ids=(key,v,w,x)
                used=sum(k!=0 for k in ids)
                check(ids==tuple(range(key,key+used))+(0,)*(4-used),'Unexpected choice IDs')
            else:
                check(v==key+1 and (w,x) in ((0,0),(v+1,v+2)),'Unexpected choice IDs')
            for i,k in enumerate((key,v,w,x)):
                if not k:continue
                check(k not in found and k<=count,'Repeated choice ID')
                found[k]=(pos+6*i,True)
    check(list(found)==list(range(1,count+1)),'String table does not match the static controls')
    return list(found.values())

def continuation(gap):
    # A newline or documented inline color pushes can split one utterance.
    return gap in (b'A\0',b'\x01\x00\xff\x99\0\0J\0',b'\x01\x00\xff\xff\xff\0J\0',
                   b'A\0\x01\x00\xff\x99\0\0J\0',b'\x01\x00\xff\xff\xff\0J\0A\0')

class Scene:
    api_version=1
    version='1.0.0'
    format_id='vn_hypack_local:scene'
    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config)==CFG,'Select Nurse Love Addiction English')
    def parse(self,raw,config):
        self.validate_config(config)
        head,code,fields=split(raw)
        marks=refs(code,len(fields))
        pin=sha256(head[:4]+head[8:56]+head[60:]).hexdigest()
        original=bytes.fromhex(CODES[pin]) if pin in CODES else None
        index=0
        units=[]
        owner=None
        for i,(value,(p,choice)) in enumerate(zip(fields,marks)):
            if not i or choice or not continuation(code[marks[i-1][0]+8:p]):owner=None
            label=BRACKETS.fullmatch(value)
            if label:
                check(not choice and i+1<len(fields) and code[p+8:marks[i+1][0]]==b'A\0','Misplaced label')
                check(original is None or index<len(original),'Unexpected extra speaker label')
                owner=label[1] if original is None else LABELS[original[index]]
                display=label[1]
                index+=1
                kind='label'
            else:
                display=value
                kind='choice' if choice else 'line'
            units.append(Unit(f'{kind}-{i+1:04d}',display,speaker=None if label else owner,order=i))
        check(original is None or index==len(original),'Missing speaker label')
        return Document(self.format_id,raw,tuple(units),len(head))

    def render(self,document,translations,config):
        check(type(document)is Document and isinstance(translations,Mapping),'Expected an SA10 document')
        doc=self.parse(document.raw,config)
        check(document==doc and doc.state==document.state and set(translations)<={u.key for u in doc.units},'Changed snapshot or unknown translation key')
        head=bytearray(doc.raw[:doc.state])
        body=bytearray()
        for u in doc.units:
            s=translations.get(u.key,u.source)
            check(type(s)is str and 0<len(s)<=8192 and s.isprintable() and '[' not in s and ']' not in s
                  and re.findall(r'\\%|[\\%]',s)==re.findall(r'\\%|[\\%]',u.source),'Keep native text escapes and markers intact')
            if u.key.startswith('label-'):s='['+s+']'
            encoded=s.encode('utf8')+b'\0'
            encoded+=bytes(len(encoded)%2)
            body+=struct.pack('<H',len(encoded)+2)+encoded
            check(len(head)+len(body)<=MAX,'SA10 size limit exceeded')
        struct.pack_into('<I',head,56,len(body))
        body+=bytes(-len(body)%16)
        struct.pack_into('<I',head,4,len(head)+len(body))
        result=bytes(head+body)
        fresh=self.parse(result,config)
        check([(u.key,u.source)for u in fresh.units]==[(u.key,translations.get(u.key,u.source))for u in doc.units],
              'SA10 edit changed the field order')
        return result
