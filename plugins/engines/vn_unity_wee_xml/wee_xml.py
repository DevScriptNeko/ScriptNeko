"""Independent bounded WEE-row XML projection. No game or external code included.

The XML syntax is parsed, never evaluated. Only explicitly selected language and
strict direct translation fields with no suspected controls are editable.
"""
from dataclasses import dataclass
from xml.parsers import expat
import unicodedata
import re

MAX_XML=1024*1024
MAX_ROWS=100000
MAX_VALUE=65536
URL=re.compile(r"(?i)(?:https?://|www\.)")

class InvalidXML(ValueError): pass

@dataclass(frozen=True)
class Row:
    key: str
    value: str
    start: int
    end: int
    speaker: str | None = None


def plain(s):
    return (type(s) is str and len(s)<=MAX_VALUE and bool(s.strip())
            and not any(c in s for c in '[]<>\\{}%$@#|^~_\r\n')
            and URL.search(s) is None
            and not any(unicodedata.category(c) in ('Cc','Cf','Zl','Zp','Cs') for c in s))


def character_name(value):
    name = value.strip()
    if (not 0 < len(name) <= 256 or any(not char.isprintable() or char in '<>{}\\' for char in name)):
        return None
    return name


def open_end(raw,start):
    quote=None
    for i in range(start,min(len(raw),start+8192)):
        c=raw[i]
        if quote is not None:
            if c==quote:quote=None
        elif c in (34,39):quote=c
        elif c==62:return i+1
    raise InvalidXML('opening tag exceeds bound')


def parse(raw, language, check=lambda:None, *, admit=plain):
    if type(raw) is not bytes or not 0<len(raw)<=MAX_XML or type(language) is not str or language not in ('en','ja'):
        raise InvalidXML('invalid XML input or explicit language')
    check()
    try:text=raw.decode('utf-8','strict')
    except UnicodeError as e:raise InvalidXML('expected UTF-8') from e
    p=expat.ParserCreate('UTF-8');stack=[];rows=[];identifiers=set();row_count=0;units=[]
    def reject(*args):raise InvalidXML('DTD, entity declarations and processing instructions are refused')
    def declaration(version,encoding,standalone):
        if version!='1.0' or (encoding is not None and encoding.lower() not in ('utf-8','utf8','utf-16')):
            raise InvalidXML('only XML 1.0 with the explicitly observed declarations is admitted')
    def start(name,attrs):
        nonlocal row_count
        depth=len(stack)
        if depth==0:
            if name!='document' or set(attrs)!={'script','lang'} or attrs['lang']!=language or not attrs['script'] or len(attrs['script'])>4096:
                raise InvalidXML('unexpected document metadata')
        elif depth==1:
            if name!='row' or set(attrs)!={'line'} or not attrs['line'] or len(attrs['line'])>256 or attrs['line'] in identifiers:
                raise InvalidXML('unexpected or duplicate row metadata')
            identifiers.add(attrs['line']);row_count+=1
            if row_count>MAX_ROWS:raise InvalidXML('row limit')
        elif depth==2:
            if name not in ('character','translation') or attrs:raise InvalidXML('unexpected row field')
            stack[-1]['children'].append(name)
        else:raise InvalidXML('nested field is opaque')
        stack.append({'name':name,'children':[],'text':[],'start':open_end(raw,p.CurrentByteIndex),'row':row_count})
    def chars(value):
        if stack:stack[-1]['text'].append(value)
        elif value.strip():raise InvalidXML('text outside root')
    def end(name):
        if not stack or stack[-1]['name']!=name:raise InvalidXML('unmatched tag')
        item=stack.pop();value=''.join(item['text'])
        if name in ('document','row') and value.strip():raise InvalidXML('mixed parent content')
        if name=='row' and item['children'] not in (['translation'],['character','translation']):raise InvalidXML('unknown row fields')
        if name=='character':
            stack[-1]['speaker'] = character_name(value)
        if name=='translation':
            stop=p.CurrentByteIndex
            if stop<item['start']:return  # self-closing node
            original=raw[item['start']:stop]
            if b'<' not in original and admit(value):
                key=f'row-{item["row"]:06d}';units.append(Row(key,value,item['start'],stop,stack[-1].get('speaker')))
    p.StartElementHandler=start;p.EndElementHandler=end;p.CharacterDataHandler=chars
    p.StartDoctypeDeclHandler=reject;p.EntityDeclHandler=reject;p.ExternalEntityRefHandler=reject;p.ProcessingInstructionHandler=reject;p.XmlDeclHandler=declaration
    try:
        for pos in range(0,len(text),4096):
            check();p.Parse(text[pos:pos+4096],False)
        check();p.Parse('',True)
    except expat.ExpatError as e:raise InvalidXML('malformed XML') from e
    if stack or not row_count:raise InvalidXML('document has no rows')
    return tuple(units)


def render(raw,language,replacements,check=lambda:None):
    if type(replacements) is not dict or len(replacements)>MAX_ROWS:
        raise InvalidXML('replacements require a bounded plain dictionary')
    targets=replacements.copy();base=parse(raw,language,check);known={r.key:r.value for r in base}
    encoded={};encoded_total=0
    for key,value in targets.items():
        if type(key) is not str or key not in known or not plain(value):raise InvalidXML('unknown key or unsafe target')
        if value==known[key]:continue
        try:encoded[key]=value.replace('&','&amp;').encode('utf-8','strict')
        except UnicodeError as e:raise InvalidXML('invalid target unicode') from e
        encoded_total+=len(encoded[key])
        if encoded_total>MAX_XML:raise InvalidXML('encoded targets exceed bound')
    pieces=[];pos=0;size=0
    def append(part):
        nonlocal size
        size+=len(part)
        if size>MAX_XML:raise InvalidXML('edited XML exceeds bound')
        pieces.append(part)
    for i,r in enumerate(base):
        if i % 256 == 0:check()
        append(raw[pos:r.start]);value=targets.get(r.key,r.value)
        append(raw[r.start:r.end] if value==r.value else encoded[r.key]);pos=r.end
    append(raw[pos:]);out=b''.join(pieces)
    after=parse(out,language,check)
    if [(r.key,r.value,r.speaker) for r in after]!=[(r.key,targets.get(r.key,r.value),r.speaker) for r in base]:raise InvalidXML('projection changed')
    return out

