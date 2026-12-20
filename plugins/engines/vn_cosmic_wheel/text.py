# SPDX-License-Identifier: GPL-3.0-only
"""Static UTE references and plain UTF-8 table. No game code is executed."""
from collections import defaultdict,deque,Counter
from collections.abc import Mapping
from hashlib import sha256
import re,struct
from scriptneko.sdk import Document, Unit, FormatError
from .names import SPEAKERS

LANG='lang_en.ini'
CONFIG={'variant':'cosmic-en-ute-440-v1'}
MAGIC=b'SN-CW1\0'
CAP=12*1024**2
BOM=b'\xef\xbb\xbf'
SHAPE='aa299b554a7134837adbaec1d724264af328cd3874e777adb192cf607da05a77'
TAG=re.compile(r'\[[^\[\]]*\]|[^\[\]]+|\[|\]')
SYMBOL=re.compile(r'%[A-Za-z0-9_]+%|\$[A-Za-z0-9_]+|\*')
PLAIN=re.compile(r'%[^%\s]+%')

def check(ok,why):
    if not ok:raise FormatError('cosmic',why)

def pack(files):
    out=bytearray(MAGIC)
    for name,b in sorted(files.items()):
        key=name.encode('utf8')
        check(0<len(key)<=200 and type(b)is bytes and 0<len(b)<=CAP,'Invalid native file')
        out.extend(struct.pack('<HI',len(key),len(b)))
        out.extend(key);out.extend(b)
        check(len(out)<=CAP,'Text bundle exceeds limit')
    return bytes(out)

def split(raw):
    check(type(raw)is bytes and len(raw)<=CAP and raw.startswith(MAGIC),'Wrong script bundle')
    pos=len(MAGIC);files={}
    while pos<len(raw):
        check(pos+6<=len(raw) and len(files)<441,'Unexpected bundle length')
        a,b=struct.unpack_from('<HI',raw,pos);pos+=6
        check(0<a<=200 and 0<b and pos+a+b<=len(raw),'Invalid bundle entry')
        try:name=raw[pos:pos+a].decode('utf8')
        except UnicodeError as e:raise FormatError('encoding','Invalid script key')from e
        pos+=a
        check(name not in files and (name==LANG or re.fullmatch(r'[\w_/-]+\.ute',name)),'Unexpected script filename')
        files[name]=raw[pos:pos+b];pos+=b
    check(len(files)==441 and LANG in files and raw==pack(files),'Expected all 440 scripts and the EN table')
    return files

def decode(files):
    try:return {k:v.decode('utf-8-sig') for k,v in files.items()}
    except UnicodeError as e:raise FormatError('encoding','Invalid UTF-8 script')from e

def layout(script):
    # Preserve the single unfinished [HIDE prefix exactly as shipped.
    return list(re.finditer(r'\[[^\[\]]*\]|\[HIDE(?=\[)|[^\[\]]+|\[|\]',script))

def speaker(states):
    return next(iter(states)) if len(states)==1 and None not in states else None

def analyze(name,body,keys,occurrences,choices,stats):
    tokens=layout(body)
    op=[]
    labels=defaultdict(list)
    for i,m in enumerate(tokens):
        token=m[0]
        if token.startswith('[') and token.endswith(']'):
            kind,_,arg=token[1:-1].partition(':')
            if kind=='SETMARKER':labels[arg].append(i)
        elif token=='[HIDE':kind,arg='OPAQUE',''
        else:kind,arg='TEXT',token
        op.append((kind,arg))
    # Directed branch edges. At a join retain a name only on agreement.
    incoming=[set()for _ in op]
    edges=[set()for _ in op]
    start={0}
    for i,(kind,arg) in enumerate(op):
        targets=[]
        if kind in ('QUESTION','QUESTIONS'):
            options=arg.split('|')
            check(len(options)%2==0,'Odd choice layout')
            targets=options[1::2]
        elif kind in ('GOTOMARKER','GOTOMAKER'):targets=[arg]
        elif kind in ('CHECKTRIGGER','CHECKMARKER','CHEKCMARKER'):
            targets=[arg.split(',')[-1]]
        if kind not in ('END','END_1','QUESTION','GOTOMARKER') and i+1<len(op):
            edges[i].add(i+1)
        for label in targets:
            if kind in ('QUESTION','QUESTIONS') and '=' in label:
                label=label.rsplit('=',1)[1]
                stats['conditioned_choice_targets']+=1
            if label.startswith('@'):
                stats['external_targets']+=1
                continue
            matches=labels[label]
            if len(matches)==1:edges[i].update(matches)
            else:
                start.update(matches)
                stats['missing_or_ambiguous_marker_targets']+=1
                if i+1<len(op):start.add(i+1)
        if kind in ('LOAD','GOTOMAKER','CHEKCMARKER','QUESTIONS','OPAQUE') and i+1<len(op):
            start.add(i+1)
    if not tokens:return []
    queue=deque()
    for i in sorted(start):
        incoming[i].add(None);queue.append(i)
    for step in (0,1):
        if step:
            # Analyze disconnected branches without assuming a preceding voice.
            for i,(kind,arg) in enumerate(op):
                if not incoming[i] and kind=='VAR':
                    incoming[i].add(None);queue.append(i)
        while queue:
            i=queue.popleft()
            kind,arg=op[i]
            active={SPEAKERS.get(arg)} if kind=='VAR' else incoming[i]
            for j in edges[i]:
                if not active<=incoming[j]:
                    incoming[j].update(active);queue.append(j)
    loose=[]
    for i,(kind,arg) in enumerate(op):
        m=tokens[i]
        if kind=='VAR' and arg not in SPEAKERS:stats['unknown_narrator_tags']+=1
        if kind=='TEXT' and arg.strip():
            voice=speaker(incoming[i])
            if arg in keys:
                occurrences[arg].add(voice)
                stats['dialogue_refs']+=1
                if voice:stats['named_occurrences']+=1
                if len(incoming[i])>1:stats['conflict_occurrences']+=1
            else:
                check(not arg.startswith('[') and '%' not in arg,'Unexpected inline text or unresolved token')
                loose.append((m.start(),m.end(),voice,'line'))
        elif kind in ('QUESTION','QUESTIONS'):
            p=m.start()+len(kind)+2
            for index,opt in enumerate(arg.split('|')):
                if not index%2:
                    if opt in keys:
                        choices.add(opt);stats['choice_refs']+=1
                    else:
                        check(opt.strip() and '%' not in opt,'Unknown choice key')
                        loose.append((p,p+len(opt),None,'option'))
                p+=len(opt)+1
    return loose

def project(files):
    strings=decode(files)
    body=strings[LANG]
    rows=body.split('\r\n')
    check(len(rows)==25203 and all(s.count('\t')==1 for s in rows),'Unexpected TSV row count')
    fields=[tuple(s.split('\t')) for s in rows]
    keys={k for k,_ in fields}
    check(len(keys)==25203 and fields.count(('',''))==1,'Unexpected TSV keys')
    refs=defaultdict(set);choices=set();stats=Counter()
    inline=[]
    for name in sorted(files):
        if name==LANG:continue
        for a,b,who,typ in analyze(name,strings[name],keys,refs,choices,stats):
            inline.append((name,a,b,who,typ))
    spans=[];pos=0
    for i,(key,value) in enumerate(fields,1):
        a=pos+len(key)+1;b=a+len(value)
        pos=b+2
        if not key:continue
        check(PLAIN.fullmatch(key) and value.strip(),'Malformed native language row')
        if key=='%bed_menu_11%':
            check(value=='%gen_back_btn%','Preserve the live alias')
            stats['aliases']+=1
            continue
        who=speaker(refs.get(key,set())) if key not in choices else None
        role='choice' if key in choices else ('text' if key in refs else 'ui')
        spans.append((LANG,a,b,who,role))
    spans+=inline
    stats.update({'loose_inline':len(inline),'dialogue_keys':len(refs),'choice_keys':len(choices),
                  'shared_dialogue_and_choice_keys':len(set(refs)&choices),'total':len(spans)})
    masked=sha256()
    groups=defaultdict(list)
    for name,a,b,who,role in spans:groups[name].append((a,b))
    for name in sorted(files):
        masked.update(name.encode()+b'\0'+bytes([files[name].startswith(BOM)]))
        seq=strings[name];pos=0
        for a,b in groups[name]:
            value=seq[a:b]
            check(pos<=a<b<=len(seq) and len(value)<=8192 and value.isprintable() and value.strip(),'Malformed display range')
            masked.update(seq[pos:a].encode('utf8')+b'\0'+b'\0'.join(x.encode()for x in SYMBOL.findall(value))+b'\0')
            pos=b
        masked.update(seq[pos:].encode('utf8')+b'\0')
    return strings,spans,masked.hexdigest(),stats

class Dialogue:
    api_version=1
    version='1.0.0'
    format_id='vn_cosmic_wheel:english'
    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config)==CONFIG,'Choose the 440-script EN edition')

    def parse(self,raw,config):
        self.validate_config(config)
        files=split(raw)
        strings,spans,shape,stats=project(files)
        check(shape==SHAPE,'Locked control, language key, label or marker changed')
        units=tuple(Unit(f'{role}-{i:05d}',strings[name][a:b],speaker=who,order=i)
                    for i,(name,a,b,who,role) in enumerate(spans))
        return Document(self.format_id,raw,units,tuple(spans))
    def render(self,document,translations,config):
        check(type(document) is Document and isinstance(translations,Mapping),'Expected an inspected script bundle')
        doc=self.parse(document.raw,config)
        check(doc==document and set(translations)<={u.key for u in doc.units},'Unknown key or stale script snapshot')
        files=split(doc.raw)
        strings=decode(files)
        changes=defaultdict(list)
        for unit,(name,a,b,who,role) in zip(doc.units,doc.state):
            value=translations.get(unit.key,unit.source)
            if value==unit.source:continue
            check(type(value) is str and 0<len(value)<=8192 and value.isprintable() and value.strip(),'Non-printable, empty or overlong translation')
            check(not set(value)&set('[]|') and SYMBOL.findall(value)==SYMBOL.findall(unit.source),'Retain native placeholders and emphasis in order')
            check(value.count('$')==unit.source.count('$') and value.count('%')==unit.source.count('%'),'Unexpected variable delimiter')
            changes[name].append((a,b,value))
        if not changes:return doc.raw
        for name,edits in changes.items():
            pos=0;fragments=[];body=strings[name]
            for a,b,value in edits:
                fragments.extend((body[pos:a],value));pos=b
            fragments.append(body[pos:])
            files[name]=(BOM if files[name].startswith(BOM) else b'')+''.join(fragments).encode('utf8')
        after=self.parse(pack(files),config)
        check([(u.key,u.speaker,translations.get(u.key,u.source))for u in doc.units]==[(u.key,u.speaker,u.source)for u in after.units],'Native positions or values changed')
        return after.raw
