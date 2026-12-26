# SPDX-License-Identifier: GPL-3.0-only
"""Project only independently confirmed literal Chrono UI render fields."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import re

from .chrono_jotter import ChronoJotterKag,VARIANT as adjacent
from .chrono_jotter_extended import ExtendedChronoJotterKag,VARIANT as anonymous
from .scenario import KagScenario
from scriptneko.sdk import Document,FormatError,Unit


DIALECT='chrono-direct-interface-literals-v1'
ENCODINGS=frozenset(('utf-16-le','utf-16-be','utf-8','utf-8-sig'))
SCOPED_LANGUAGES={'system-string-en':'english','system-string-zh-cn':'schinese'}
SCRIPTS=frozenset(('script','script-effects','script-flags','chapter'))
MODES=frozenset((*SCRIPTS,'nameplates','selection-menu','system-string',*SCOPED_LANGUAGES,'education'))
SYSTEM_KEYS=frozenset(('关闭游戏','返回标题','保存存档','读取存档'))
LANGUAGES=frozenset(('schinese','tchinese','english','japanese'))
K_BACKENDS={'adjacent':(ChronoJotterKag,adjacent),'anonymous':(ExtendedChronoJotterKag,anonymous),
            'plain':(KagScenario,'kag-text-v1')}
DQ=r'"(?P<value>(?:\\.|[^"\\\r\n])*)"'
TOKEN=re.compile(r'''//[^\r\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*' ''',re.X)
SLOT=re.compile(r'@[1-3]|(?<!&)&[A-Za-z0-9]|\[r\]')
ESCAPES={'n':'\n','r':'\r','t':'\t','\\':'\\','"':'"',"'":"'"}
FIELDS=re.compile(r'^[ \t]*"(?P<key>[A-Za-z_]+)"[ \t]*=>[ \t]*(?P<field>[^\r\n]+?)[ \t]*,?[ \t]*\r?$',re.M)
EDU=re.compile(r'^(?P<indent>[ \t]*)\(const\)[ \t]*%\[[ \t]*\r?\n(?P<record>.*?)^(?P=indent)\][ \t]*,?[ \t]*\r?$',re.M|re.S)
KAG_LINE=re.compile(r'^[ \t]*@(?:selbutton|htext)(?=[ \t])[^\r\n]*',re.M)
KAG_TAG=re.compile(r'\[(?:selbutton|htext)(?=[ \t])(?:"[^"\r\n]*"|\'[^\'\r\n]*\'|[^\]"\'\r\n])*\]')
KAG_ATTR=re.compile(r'''(?P<key>[A-Za-z_][\w]*)[ \t]*=[ \t]*(?:(?P<quote>["'])(?P<value>(?:\\.|(?!(?P=quote))[^\\\r\n])*)(?P=quote)|(?P<expression>[^\s\]]+))''')
MENU=re.compile(r'\bnew[ \t]+KAGMenuItem\(\s*this\s*,\s*'+DQ+r'\s*,')
DICT=re.compile(r'^[ \t]*"(?P<key>[^"\r\n]+)"\s*=>\s*%\[(?P<record>[^\r\n]+)\]\s*,?',re.M)
LOCALE=re.compile(r'\b(?P<lang>[a-z]+)\s*:\s*'+DQ)


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    value: str
    quote: str
    kind: str


def unescape(value):
    try:
        return re.sub(r'\\(.)',lambda match: ESCAPES[match[1]],value)
    except KeyError:
        return None


def without_comments(text):
    return TOKEN.sub(lambda match: ''.join(c if c in '\r\n' else ' ' for c in match[0])
                     if match[0].startswith(('//','/*')) else match[0],text)


def kag_fields(text):
    offset=0
    block=None
    fences={'iscript':'endscript','ignore':'endignore','macro':'endmacro'}
    for line in text.splitlines(keepends=True):
        lower=line.strip().casefold()
        if block:
            if lower in {'@'+block,'['+block+']'}:
                block=None
        elif lower and not lower.startswith(';'):
            match=re.match(r'^(?:@|\[)([a-z]+)\b',lower)
            if match and match[1] in fences:
                block=fences[match[1]]
            else:
                commands=KAG_LINE.finditer(line) if lower.startswith('@') else KAG_TAG.finditer(line)
                for command in commands:
                    literal=[attr for attr in KAG_ATTR.finditer(command[0]) if attr['key']=='text']
                    if len(literal)!=1:
                        continue
                    attr=literal[0]
                    if (value:=attr['value']) and value.strip() and not value.startswith(('&','%')) and '\\' not in value:
                        first=offset+command.start()+attr.start('value')
                        yield Span(first,first+len(value),value,attr['quote'],'kag')
        offset+=len(line)


def tjs_fields(text,mode):
    clean=without_comments(text)
    if mode=='selection-menu':
        for match in MENU.finditer(clean):
            if (value:=unescape(match['value'])) and value.strip():
                yield Span(*match.span('value'),value,'"','tjs')
    elif mode=='system-string' or mode in SCOPED_LANGUAGES:
        scoped=SCOPED_LANGUAGES.get(mode)
        seen=set()
        for entry in DICT.finditer(clean):
            if entry['key'] not in SYSTEM_KEYS:
                continue
            if scoped and (entry['key'] in seen or
                           not re.fullmatch(r'[ \t]*x(?:[ \t]*,[ \t]*x){3}[ \t]*',
                                            LOCALE.sub('x',entry['record']))):
                raise FormatError('syntax','Expected distinct literal system prompt rows')
            seen.add(entry['key'])
            row=list(LOCALE.finditer(entry['record']))
            if len(row)!=4 or {field['lang'] for field in row}!=LANGUAGES:
                raise FormatError('syntax','Unexpected system prompt language dictionary shape')
            for field in row:
                if scoped and field['lang']!=scoped:
                    continue
                value=unescape(field['value'])
                if value is None or scoped and not value.strip():
                    raise FormatError('syntax','Unsupported escape in system prompt')
                start=entry.start('record')+field.start('value')
                yield Span(start,start+len(field['value']),value,'"','tjs')
        if scoped and seen!=SYSTEM_KEYS:
            raise FormatError('syntax','Incomplete system prompt table')
    elif mode=='education':
        for record in EDU.finditer(clean):
            fields=list(FIELDS.finditer(record['record']))
            props={field['key']:field for field in fields}
            if len(fields)!=len(props):
                continue
            values={key:field['field'] for key,field in props.items()}
            if (values.get('ctype')!='"text"' or values.get('use')!='1' or values.get('flagname','void')!='void'
                    or 'name' not in props or '%[' in record['record']):
                continue
            field=props['name']
            quoted=re.fullmatch(DQ,field['field'])
            if quoted and (value:=unescape(quoted['value'])) and value.strip():
                start=record.start('record')+field.start('field')+quoted.start('value')
                yield Span(start,start+len(quoted['value']),value,'"','tjs')


def encoded_span(span,target):
    if span.kind=='chapter':
        from .chrono_chapters import literal
        return literal(target)
    if not target.strip() or '\x00' in target or Counter(SLOT.findall(target))!=Counter(SLOT.findall(span.value)):
        raise FormatError('text','Preserve the visible literal and its substitution, shortcut and line markers')
    if span.kind=='kag':
        if span.quote in target or any(char in target for char in '\\\r\n') or target.startswith(('&','%')):
            raise FormatError('text','A KAG UI target must remain a single non-expression quoted field')
        return target
    if Counter(c for c in target if c in '\n\r\t')!=Counter(c for c in span.value if c in '\n\r\t'):
        raise FormatError('text','Preserve the system prompt line and tab layout')
    return target.replace('\\','\\\\').replace('"','\\"').replace('\r','\\r').replace('\n','\\n').replace('\t','\\t')


class ChronoInterface:
    api_version=1
    format_id='vn_kirikiri:chrono-jotter-direct-ui'
    version='1.0.0'

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','encoding','mode','body'}
                or config['variant']!=DIALECT or config['encoding'] not in ENCODINGS or config['mode'] not in MODES
                or config['body'] not in K_BACKENDS.keys()|{'none'} or config['body']!='none' and config['mode'] not in SCRIPTS
                or config['mode']=='chapter' and (not self.format_id.endswith('-role-extras')
                    or config['encoding']!='utf-16-le' or config['body']!='anonymous')
                or config['mode']=='script-flags' and (not self.format_id.endswith('-role-extras')
                    or config['encoding']!='utf-16-le' or config['body']!='adjacent')
                or config['mode']=='script-effects' and (not self.format_id.endswith('-role-extras')
                    or config['body'] not in ('adjacent','anonymous'))
                or config['mode']=='nameplates' and self.format_id!='vn_kirikiri:chrono-jotter-direct-ui'
                or config['mode'] in ('script-effects','nameplates') and config['encoding']!='utf-16-le'):
            raise FormatError('config','Select an explicit qualified Chrono interface source recipe')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>4*1024**2:
            raise FormatError('limit','Chrono interface source exceeds its exact local bound')
        text,encoding,bom=KagScenario._decode(raw,config['encoding'])
        if config['mode']=='nameplates':
            from .chrono_nameplates import fields
            if bom!=b'\xff\xfe':
                raise FormatError('encoding','Expected the native nameplate BOM')
            spans=fields(text)
        else:
            resolver=kag_fields(text) if config['mode'] in SCRIPTS else tjs_fields(text,config['mode'])
            spans=tuple((f'ui-{index:04}',span) for index,span in enumerate(resolver,1))
            if config['mode']=='chapter':
                from .chrono_chapters import caption
                if bom!=b'\xff\xfe':
                    raise FormatError('encoding','Expected the native chapter BOM')
                spans+=(('ui-page-caption',Span(*caption(text),'','chapter')),)
        body=None
        if config['body']!='none':
            impl, dialect=K_BACKENDS[config['body']]
            body=impl().parse(raw,dict(variant=dialect,encoding=config['encoding']))
        original=body.units if body else ()
        units=original+tuple(Unit(key,span.value,order=index) for index,(key,span) in enumerate(spans,len(original)))
        return Document(self.format_id,raw,units,(tuple(sorted(config.items())),encoding,bom,text,spans,body))

    def render(self,document,translations,config):
        checked=self.parse(document.raw,config)
        if document!=checked or document.state!=checked.state or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Expected the unchanged qualified UI snapshot')
        known={unit.key:unit.source for unit in checked.units}
        targets=KagScenario._capture_targets(translations,known)
        cfg,encoding,bom,text,spans,body=checked.state
        if body:
            impl,dialect=K_BACKENDS[config['body']]
            original={key:value for key,value in targets.items() if not key.startswith('ui-')}
            revised=impl().render(body,original,dict(variant=dialect,encoding=config['encoding']))
            _cfg,encoding,bom,text,spans,_body=self.parse(revised,config).state
        patches=[(span.start,span.end,encoded_span(span,targets[key])) for key,span in spans
                 if key in targets and targets[key]!=span.value]
        # Chapter keys follow the existing UI keys for stable ordering,
        # although their source span precedes every choice in the file.
        for start,end,value in sorted(patches,reverse=True):
            text=text[:start]+value+text[end:]
        if config['mode']=='selection-menu':
            for key,span in spans:
                target=targets.get(key,span.value)
                if (span.value.partition('\t')[1:]!=target.partition('\t')[1:]
                        or span.value.count('&')!=target.count('&')):
                    raise FormatError('text','Preserve menu access keys and shortcut labels')
        try:
            rendered=bom+text.encode(encoding,errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding','Invalid character in interface text') from error
        result=self.parse(rendered,config)
        expected=[(unit.key,targets.get(unit.key,unit.source),unit.speaker) for unit in checked.units]
        if [(unit.key,unit.source,unit.speaker) for unit in result.units]!=expected:
            raise FormatError('structure','The Chrono interface edit changed the lexical or speaker structure')
        return rendered
