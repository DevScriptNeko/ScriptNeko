# SPDX-License-Identifier: GPL-3.0-only
"""Additional editable Seven Days menu-choice labels with frozen KAG controls."""
from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import FormatError, Unit

from .scenario import MAX_UNITS
from .seven_days import CONDITION, SPEAKER, Span, VARIANT, SevenDaysEnglish, literal

ID='vn_kirikiri:seven-days-en-choice-literals'
CONFIG={'variant':'seven-days-en-source-choice-literals-v1'}
# Native paired English/Japanese choice statements have a quoted label and
# the same optional condition, local archive/storage key and route reference.
CHOICE=re.compile(r'(?P<before>(?:\[if exp="[^"\[\]\r\n]+"\])?\[setsel text=")'
                  r'(?P<label>[^"\[\]&<>\r\n]{1,512})'
                  r'(?P<after>"(?: storage=(?:"[^"\[\]\r\n]+"|&f\.相手\+\x27戦\.ks\x27))?'
                  r' target="\*[^"\[\]\r\n]+"\](?:\[endif\])?)')
QUOTED=re.compile(r'(?P<open>\[「\]|\[『\])(?P<body>.*)(?:\[」\]|\[』\])')


def valid_label(text):
    return literal(text) and len(text)<=512 and not any(c in text for c in '"&<>\\')


class SevenDaysEnglishChoices(SevenDaysEnglish):
    format_id=ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the explicit Seven Days English choice variant')

    def parse(self,raw,config):
        self.validate_config(config)
        story=SevenDaysEnglish().parse(raw,{'variant':VARIANT})
        lines=raw[2:].decode('utf-16-le').splitlines(keepends=True)
        additions=[]
        offset=0
        for i,line in enumerate(lines):
            at=offset
            offset+=len(line)
            if i<1 or i+3>=len(lines) or lines[i-1].strip()!=CONDITION:
                continue
            if lines[i+1].strip()!='[else]' or lines[i+3].strip()!='[endif]':
                continue
            opening=line.strip()
            source=CHOICE.fullmatch(opening)
            shift=at+len(line)-len(line.lstrip())
            if source is not None:
                japanese=CHOICE.fullmatch(lines[i+2].strip())
                if japanese is None or (source['before'],source['after'])!=(japanese['before'],japanese['after']):
                    continue
                if not valid_label(source['label']) or ('[if' in source['before'])!=source['after'].endswith('[endif]'):
                    continue
                key=f'line-{i+1}-choice'
                additions.append((Span(key,shift+source.start('label'),shift+source.end('label')),
                                  Unit(key,source['label'])))
                continue
            # Two native forms of a complete single-line quoted branch omit
            # the clear tag or follow it with a scene-graphics clear command.
            quote_text=opening.removesuffix('[c][clearsg]')
            quoted=QUOTED.fullmatch(quote_text)
            if (quoted is None or quote_text[-2]!=('」' if quoted['open']=='[「]'else '』')
                    or '[' in quoted['body'] or ']' in quoted['body']):
                continue
            alternate=lines[i+2].strip()
            if not alternate or alternate.startswith(('@','*',';','[')):
                continue
            body=quoted['body']
            target=body.strip(' \t')
            if not literal(target):
                continue
            key=f'line-{i+1}-extra-quote'
            start=shift+quoted.start('body')+len(body)-len(body.lstrip(' \t'))
            speaker=SPEAKER.fullmatch(lines[i-2].strip()) if i>=2 else None
            additions.append((Span(key,start,start+len(target)),Unit(key,target,speaker=speaker[1]if speaker else None)))
        if len(story.units)+len(additions)>MAX_UNITS:
            raise FormatError('limit','Scenario contains too many editable spans')
        merged=sorted((*zip(story.state,story.units),*additions),key=lambda row:row[0].first)
        return replace(story,format_id=ID,state=tuple(span for span,_ in merged),
                       units=tuple(replace(unit,order=i) for i,(_,unit) in enumerate(merged)))

    def render(self,document,translations,config):
        if isinstance(translations,Mapping):
            translations=dict(translations)
            for key,value in translations.items():
                if isinstance(key,str) and key.endswith('-choice') and not valid_label(value):
                    raise FormatError('choice','Choice text must preserve the quoted command argument')
        return super().render(document,translations,config)
