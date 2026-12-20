# SPDX-License-Identifier: GPL-3.0-only
"""NekoNovel dialogue plus static label-backed variable literals."""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from plugins.vn_nknoevl.dialogue import NKDialogue, VARIANT as DIALOGUE_VARIANT
from scriptneko.sdk import Document, FormatError, Unit

VARIANT='nekonovel-dialogue-label-values-v1'
ASSIGN=re.compile(r'^(?:변수|정변수)[ \t]+(?P<key>\S+)[ \t]*=[ \t]*"(?P<body>[^"\r\n]*)"[ \t]*$')
KEY=re.compile(r'[^ \t\r\n{}"=]{1,128}\Z')

@dataclass(frozen=True)
class State:
    dialogue: Document
    variables: tuple

class NKScenePlus:
    api_version=1
    format_id='vn_nknoevl_extra:scene-plus'
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','actors','display_keys'}
                or config['variant']!=VARIANT or type(config['display_keys']) is not list
                or not 1<=len(config['display_keys'])<=128
                or any(type(k) is not str or not KEY.fullmatch(k) for k in config['display_keys'])
                or len(set(config['display_keys']))!=len(config['display_keys'])):
            raise FormatError('config','Expected reviewed static label keys and dialogue actor map')
        NKDialogue.validate_config({'variant':DIALOGUE_VARIANT,'actors':config['actors']})

    @staticmethod
    def _dialogue_config(config):
        return {'variant':DIALOGUE_VARIANT,'actors':config['actors']}

    def parse(self,raw,config):
        self.validate_config(config)
        dialogue=NKDialogue().parse(raw,self._dialogue_config(config))
        lines=raw[3:].decode('utf8').split('\r\n')
        allowed=set(config['display_keys'])
        items=[(int(unit.key.split('-')[1])-1,'d-'+unit.key,unit.source,unit.speaker)
               for unit in dialogue.units]
        variables=[]
        for ordinal,line in enumerate(lines):
            match=ASSIGN.fullmatch(line)
            if match is None or match['key'] not in allowed:continue
            key=f'v-line-{ordinal+1:06d}'
            items.append((ordinal,key,match['body'],None))
            variables.append((ordinal,key,match.span('body'),match['key']))
        items.sort(key=lambda x:x[0])
        units=tuple(Unit(key,text,speaker=speaker,order=i) for i,(_,key,text,speaker) in enumerate(items))
        return Document(self.format_id,raw,units,State(dialogue,tuple(variables)))

    def render(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('contract','Expected original scene and replacements')
        baseline=self.parse(document.raw,config)
        if document!=baseline:
            raise FormatError('snapshot','Scene snapshot differs')
        original={u.key:u.source for u in baseline.units}
        if set(replacements)-set(original):
            raise FormatError('key','Unknown scene text key')
        dchanges={key[2:]:value for key,value in replacements.items() if key.startswith('d-')}
        updated=NKDialogue().render(baseline.state.dialogue,dchanges,self._dialogue_config(config))
        lines=updated[3:].decode('utf8').split('\r\n')
        for ordinal,key,span,source_key in baseline.state.variables:
            target=replacements.get(key,original[key])
            if target==original[key]:continue
            if (type(target) is not str or not target or len(target)>8192
                    or target!=target.strip(' \t')
                    or any(ord(ch)<32 or ch in '\x7f\x85\u2028\u2029"' for ch in target)
                    or '{{' in target or '}}' in target or '//' in target):
                raise FormatError('text','Display value must remain a single quoted literal')
            match=ASSIGN.fullmatch(lines[ordinal])
            if match is None or match['key']!=source_key or match['body']!=original[key]:
                raise FormatError('snapshot','Display value assignment changed')
            start,stop=match.span('body')
            lines[ordinal]=lines[ordinal][:start]+target+lines[ordinal][stop:]
        output=b'\xef\xbb\xbf'+'\r\n'.join(lines).encode('utf8')
        fresh=self.parse(output,config)
        expected=[(u.key,replacements.get(u.key,u.source),u.speaker) for u in baseline.units]
        if [(u.key,u.source,u.speaker) for u in fresh.units]!=expected:
            raise FormatError('verify','Fresh scene text or actor readback differs')
        return output
