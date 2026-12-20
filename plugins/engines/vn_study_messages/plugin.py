# SPDX-License-Identifier: GPL-3.0-only
"""Additional multilingual chat labels in Study Steady XScript."""
import re
from dataclasses import replace
from scriptneko.sdk import Document, Unit
from plugins.vn_entis_plain import xscript

# Keep comments and CDATA opaque. Only standalone native unary tags qualify.
TAG=re.compile(r'<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|'
               r'^[ \t]*<(?P<kind>open_line_msg|line_img)(?P<fields>(?:[ \t\r\n]+[@A-Za-z_]+="[^"\r\n]*")+)[ \t\r\n]*/>[ \t]*(?=\r?$)',re.M)
KEYS={'open_line_msg':frozenset(('@l','fade','title_EN','title_JA','title_ZHTW','type')),
      'line_img':frozenset(('@l','image','myself','name_EN','name_JA','name_ZHTW'))}

class Chat(xscript.StudyXScript):
    format_id='vn_study_messages:chat'
    version='1.0.0'

    def parse(self,raw,value):
        original=super().parse(raw,value)
        language=xscript.language(value)
        text=raw.decode('utf8')
        merged=list(zip(original.state,original.units,strict=True))
        number=0
        for match in TAG.finditer(text):
            if match['fields'] is None:
                continue
            number+=1
            if number>512:
                xscript.fail('limit','Too many chat labels')
            attrs=list(xscript.ATTRIBUTE.finditer(text,*match.span('fields')))
            by_name={a[1]:a for a in attrs}
            if len(attrs)!=len(by_name) or by_name.keys()!=KEYS[match['kind']]:
                xscript.fail('layout','Unexpected Study Steady chat fields')
            field='title' if match['kind']=='open_line_msg' else 'name'
            target=by_name[field+'_'+language]
            content=xscript.unescape(target[2])
            if not xscript.is_plain(content):
                continue
            key=f'chat-{field}-{number:04d}'
            merged.append((target.span(2),Unit(key,content,order=0)))
        merged.sort(key=lambda t:t[0])
        spans=tuple(pos for pos,_ in merged)
        if any(b>c for (_,b),(c,_) in zip(spans,spans[1:])):
            xscript.fail('layout','Chat labels overlap message content')
        units=tuple(replace(u,order=n) for n,(_,u) in enumerate(merged))
        return Document(self.format_id,raw,units,spans)

def setup(context):
    context.register_format(Chat())
