# SPDX-License-Identifier: GPL-3.0-only
"""Inert Tyrano English argument and display-slot projection for Steam 2302660."""
from collections.abc import Mapping
from dataclasses import replace
import re
from scriptneko.sdk import Document, FormatError, Unit
from .plugin import English, Field, CONFIG, check, CN

FULL = {'variant': 'homicipher-en-scenes-ui-v2'}
TAGS = re.compile(r'\[([A-Za-z][\w-]*)([^\[\]\r\n]*)\]')
ARG = re.compile(r'\b(t1|t2|t|text|Et)="([^"]*)"')
ASSIGNMENT = re.compile(r"\s*(sf\.C(?:1\d|2\d|3[1-4]|90)|sf\.na|f\.Mi[1-8]|f\.Mti|f\.Mch|sf\.Swr|sf\.Lme)\s*=\s*'([^'\\]*)'\s*")
MODE = re.compile(r'''\s*e="f\.(modo[12])\s*=\s*'([^'\\]*)'"\s*''')
EXPLICIT = {'CHe','SUT1','routeEND','EPE1','EPE2','SRTe','SRLe','enc','ent'}
LOCAL = {'houT','Lt','fdais','fdait','lanT','dialog'}
TRANSPARENT = {'WO', 'WON', 'GT', 'NEE', 'LN', 'anmW', 'BGM_off', 'SE', 'MEr'}
LANG = re.compile(r'(?:JP|SC|TC|EN)[a-z]*$')


def scan(text):
    """Conservative branch join. A differing display slot cancels attribution."""
    slot = lang = None
    branches = []
    script = credit = False
    opaque = None
    position = 0
    for number, line in enumerate(text.splitlines(True), 1):
        offset = position
        position += len(line)
        clean = line.strip()
        if not clean or clean.startswith(';'):
            continue
        if opaque:
            if clean.endswith(opaque):
                opaque = None
            continue
        if clean.startswith(('/*', '[ignore]', '[html]')):
            end = '*/' if clean.startswith('/*') else '[end' + clean[1:]
            if not clean.endswith(end):
                opaque = end
            slot = None
            continue
        if clean == '[iscript]':
            slot, script = None, True
            continue
        if clean == '[endscript]':
            script = False
            continue
        if script:
            match = ASSIGNMENT.fullmatch(line)
            if lang and match:
                value = match[2]
                check(value, True)
                start = offset + match.start(2)
                yield ('field', f'default-{match[1]}-{number}', value, Field(start, start + len(value), True))
            continue
        if clean.startswith('*'):
            credit = clean == '*N2'
            slot = None
            continue
        if not clean.startswith('['):
            slot = None
            continue
        for seq, token in enumerate(TAGS.finditer(line)):
            name, args = token.groups()
            actor = CN.fullmatch(token[0])
            if actor:
                code = {'95':'11', '98':'99'}.get(actor[1], actor[1])
                slot = None if code in ('97', '99') else 'sf.C' + code
            elif name in ('if','elsif','else'):
                if name == 'if':
                    branches.append([slot, lang, [], False])
                elif branches:
                    initial, lang, ends, _ = branches[-1]
                    ends.append(slot)
                    slot = initial
                    branches[-1][3] = name == 'else'
                else:
                    slot = lang = None
                cond = re.search(r'\bs?f\.lang\s*==\s*(\d+)\b', args)
                if cond:
                    lang = cond[1] == '2'
            elif name == 'endif':
                if branches:
                    initial, lang, ends, complete = branches.pop()
                    if not complete:
                        ends.append(initial)
                    if any(s != slot for s in ends):
                        slot = None
                else:
                    slot = lang = None
            elif LANG.fullmatch(name):
                if name.startswith('EN'):
                    yield ('speaker', number, slot if name not in ('ENsut','ENc') else None, None)
            elif name not in TRANSPARENT:
                slot = None
            if name == 'VAR' and lang and (m := MODE.fullmatch(args)):
                check(m[2], True)
                a = offset + token.start(2) + m.start(2)
                yield ('field', f'mode-{number}-{seq}', m[2], Field(a, a+len(m[2]), True))
            for attr in ARG.finditer(args):
                key, raw = attr.groups()
                editable = (name in EXPLICIT and key in ('t','t1','t2')
                            or name == 'EDcon' and key == 'Et'
                            or name in LOCAL and lang and key in ('text','t')
                            or name in ('creT','creP') and credit and key == 't'
                            or name in ('lanB1','lanB2') and 'g="*EN"' in args
                            or name == 'glink' and lang and key == 'text'
                            or name == 'ptext' and key == 'text' and 'face="SHSansJP.otf"' in args
                            or name == 'ptext' and key == 'text' and 'face="SHSerifJP"' in args
                            and 'layer="0"' in args and ('size="45"' in args or 'size="60"' in args))
                if not editable or raw.startswith('&') or raw.startswith('%') and not raw.startswith('%Et|'):
                    continue
                shift = 4 if raw.startswith('%Et|') else 0
                for part, fragment in enumerate(re.finditer(r'(?:^|<br>)([^<]*)', raw[shift:])):
                    value = fragment[1].strip()
                    if not value:
                        continue
                    check(value, False)
                    a = offset + token.start(2) + attr.start(2) + shift + fragment.start(1) + len(fragment[1])-len(fragment[1].lstrip())
                    yield ('field', f'ui-{name}-{number}-{seq}-{key}-{part}', value, Field(a, a+len(value), False))


class EnglishFull(English):
    format_id = 'resource_homicipher_en:english-full'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or config != FULL:
            raise FormatError('config', 'Select Homicipher v2 source scenes')

    def parse(self, raw, config):
        self.validate_config(config)
        original = English().parse(raw, CONFIG)
        speakers, rows = {}, []
        for kind, key, value, span in scan(raw.decode('utf8')):
            if kind == 'speaker':
                speakers[key] = value
            else:
                rows.append((Unit(key, value), span))
        for unit, span in zip(original.units, original.state, strict=True):
            line = int(unit.key.split('-')[1])
            rows.append((replace(unit, speaker=speakers.get(line)), span))
        rows.sort(key=lambda pair: pair[1].start)
        if len(rows)>20000 or len({u.key for u,s in rows}) != len(rows) or any(
                a.end>b.start for (_,a),(_,b) in zip(rows, rows[1:])):
            raise FormatError('syntax', 'Duplicate, excessive or overlapping source spans')
        return Document(self.format_id, raw, tuple(replace(u,order=i) for i,(u,_) in enumerate(rows)),
                        tuple(s for _,s in rows))

    def render(self, document, translations, config):
        if type(document) is not Document or document.state != self.parse(document.raw, config).state:
            raise FormatError('snapshot', 'Changed English argument bounds')
        return super().render(document, translations, config)
