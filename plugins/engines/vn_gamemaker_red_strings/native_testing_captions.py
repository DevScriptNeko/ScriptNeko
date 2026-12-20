# SPDX-License-Identifier: GPL-3.0-only
"""Three exact native INI caption fields, preserving every other byte."""
from dataclasses import dataclass
from hashlib import sha256
import re
from scriptneko.sdk import Document,Unit,FormatError
from .native_safety import configuration,mapping,same
from .strg_display_literals import prose

ID='vn_gamemaker_red_strings:testing-layout-ini-captions'
VARIANT='red-strings-native-bar-testing-three-quoted-captions-v1'
TEMPLATE_SHA256='a4b01cd58b900fe9953bfa07ca5353c0b6305919e071855336090112f71e46ad'
CAPTIONS=re.compile(r'(?m)^caption="([^"\r\n]*)"\r?$')


def fail(code,message):
    raise FormatError(code,message)


def caption(value):
    return prose(value) and '"' not in value and '%' not in value


@dataclass(frozen=True)
class State:
    text: str
    spans: tuple
    gaps: tuple


class NativeTestingCaptions:
    api_version,version,format_id=1,'1.0.0',ID

    @staticmethod
    def validate_config(config):
        try:value=configuration(config)
        except ValueError:fail('config','Unstable native INI caption configuration')
        if value!={'variant':VARIANT}:fail('config','Select the exact three-caption native INI variant')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1<=len(raw)<=65536:fail('limit','Expected a bounded native caption INI')
        try:text=raw.decode('utf8','strict')
        except UnicodeError:fail('encoding','Native caption INI is not strict UTF-8')
        if '\0' in text:fail('encoding','Native caption INI contains NUL')
        matches=tuple(CAPTIONS.finditer(text))
        if len(matches)!=3:fail('variant','Native INI must contain exactly three reviewed quoted caption fields')
        gaps=[];position=0;units=[];spans=[]
        for ordinal,match in enumerate(matches):
            value=match.group(1)
            if not caption(value):fail('literal','Native caption contains unqualified quote, lookup key, control or layout syntax')
            gaps.append(text[position:match.start(1)]);position=match.end(1);spans.append(match.span(1))
            units.append(Unit(f'caption-{ordinal:05d}',value,order=ordinal))
        gaps.append(text[position:])
        if sha256(b'\0'.join(s.encode('utf8') for s in gaps)).hexdigest()!=TEMPLATE_SHA256:
            fail('scope','Native INI keys, sections, controls, delimiters or line endings differ from reviewed scope')
        return Document(ID,raw,tuple(units),State(text,tuple(spans),tuple(gaps)))

    def render(self,document,replacements,config):
        if type(document) is not Document:fail('snapshot','Expected original native caption document')
        before=self.parse(document.raw,config)
        if not same(document,before):fail('snapshot','Native caption document changed')
        try:changes=mapping(replacements,3)
        except ValueError:fail('mapping','Unstable native caption targets')
        if set(changes)-{u.key for u in before.units}:fail('unit','Unknown native caption identity')
        targets=[changes.get(u.key,u.source) for u in before.units]
        if any(not caption(v) for v in targets):fail('literal','Native caption cannot add quotes, lookup keys, layout or controls')
        parts=[]
        for gap,value in zip(before.state.gaps,targets):parts.extend((gap,value))
        parts.append(before.state.gaps[-1]);result=''.join(parts).encode('utf8');after=self.parse(result,config)
        if tuple(u.source for u in after.units)!=tuple(targets) or not same(document,before):fail('snapshot','Fresh native captions differ from targets')
        return result
