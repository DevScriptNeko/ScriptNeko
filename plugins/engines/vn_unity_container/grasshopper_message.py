# SPDX-License-Identifier: GPL-3.0-only
"""Bilingual Grasshopper TextAsset tables, with a literal selected source field."""
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, replace
import json
import re

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans
from .simple_textasset import decode as decode_two_fields
from .textasset_v15 import NativeScript, encode

FORMAT = 'vn_unity_container:grasshopper-message-json'
VARIANT = 'grasshopper-unity5-authored-message-dictionaries-v1'
TABLES = ('dic', 'MessageDic')
FIELDS = {'en': 'messageEN', 'ja': 'messageJP'}
ENVELOPE = b'SNGHM5\x00\x01'
CONTROLS = re.compile(r'\\(?:\r\n|[0-9]{1,16}|[\s\S])?|<[^<>\r\n]{1,256}>|%[A-Za-z0-9_]*|[\r\n\t\ufeff\u0085\u2028\u2029]')


@dataclass(frozen=True)
class Span:
    occurrences: tuple[tuple[int, int], ...]
    controls: tuple[str, ...]


def fail(code, message, location=''):
    raise FormatError(code, message, location)


def decode_native(raw):
    if type(raw) is not bytes or len(raw) < 12 or raw[-4:] != bytes(4):
        fail('native_fields', 'Grasshopper TextAsset requires its empty native path suffix')
    inner = decode_two_fields(raw[:-4])
    return NativeScript(inner.prefix, inner.bom, inner.text, raw[-4:])


def locale_envelope(locale):
    if locale not in FIELDS:
        fail('locale', 'Grasshopper supports an English or Japanese source branch')
    return ENVELOPE + locale.encode('ascii')


def decode_projection(raw):
    if type(raw) is not bytes or not raw.startswith(ENVELOPE):
        fail('variant', 'Grasshopper message requires its native package locale envelope')
    end = len(ENVELOPE) + 2
    locale = raw[len(ENVELOPE):end].decode('ascii', 'replace')
    if locale not in FIELDS:
        fail('locale', 'Grasshopper package source branch is invalid')
    return decode_native(raw[end:]), FIELDS[locale], raw[:end]


def message_rows(text, table):
    """Return repeated rows without relaxing the SDK's strict JSON parser."""
    decoder = json.JSONDecoder(parse_int=str, parse_float=str)

    def skip(position):
        while position < len(text) and text[position] in ' \t\r\n':
            position += 1
        return position

    def token(position):
        try:
            return decoder.raw_decode(text, skip(position))
        except (ValueError, RecursionError) as error:
            raise FormatError('json', 'Invalid bounded Grasshopper message entry') from error

    first = skip(0)
    first_key = skip(first + 1)
    label, end = token(first_key)
    separator = skip(end)
    start = skip(separator + 1)
    if (text[first:first + 1] != '{' or text[first_key:first_key + 1] != '"'
            or label != table or text[separator:separator + 1] != ':' or text[start:start + 1] != '{'):
        fail('variant', 'Grasshopper requires its message dictionary as the first root field')
    at = skip(start + 1)
    count = 0
    rows = defaultdict(list)
    while text[at:at + 1] != '}':
        key, end = token(at)
        sep = skip(end)
        value_start = skip(sep + 1)
        if text[at:at + 1] != '"' or type(key) is not str or not 1 <= len(key) <= 128 or text[sep:sep + 1] != ':':
            fail('json', 'Grasshopper message ID is not a bounded JSON key')
        _, end = token(value_start)
        row_text = text[value_start:end]
        rows[key].append((value_start, row_text))
        count += 1
        if count > 10000:
            fail('limit', 'Grasshopper message table exceeds its bounded row count')
        at = skip(end)
        delimiter = text[at:at + 1]
        if delimiter == '}':
            break
        if delimiter != ',':
            fail('json', 'Grasshopper message rows lack a valid delimiter')
        at = skip(at + 1)
        if text[at:at + 1] == '}':
            fail('json', 'Grasshopper message table has a trailing comma')
    parse_json_spans(text[:start] + '{}' + text[at + 1:])
    if not rows:
        fail('variant', 'Grasshopper message dictionary is empty')
    return rows


class GrasshopperMessageTable:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'table'}
                or config.get('variant') != VARIANT or config.get('table') not in TABLES):
            fail('config', 'Select the explicit Grasshopper message table')

    @staticmethod
    def selected_occurrences(occurrences):
        _, first = occurrences[0]
        if all(text == first for _, text in occurrences[1:]):
            return occurrences
        for _, text in occurrences[1:]:
            parse_json_spans(text)
        return ()

    def parse(self, raw, config):
        self.validate_config(config)
        native, selected, _ = decode_projection(raw)
        rows = message_rows(native.text, config['table'])
        units, spans = [], []
        for key, occurrences in rows.items():
            _, first = occurrences[0]
            row = parse_json_spans(first)
            selected_rows = self.selected_occurrences(occurrences)
            if not selected_rows:
                continue
            if selected_rows[0][1] != first:
                row = parse_json_spans(selected_rows[0][1])
            text_node = json_field(row, selected)
            text = json_literal(text_node)
            name = json_literal(json_field(row, 'chrName'))
            if (text is None or name is None or any(json_literal(json_field(row, k)) is None for k in FIELDS.values())
                    or not 1 <= len(key) <= 128 or len(name) > 160 or len(text) > 40000):
                fail('variant', 'Grasshopper message row differs from its authored text fields')
            if not text.strip():
                continue
            display = name.replace('\r', '').replace('\n', '').replace('\t', '').strip()
            if any(ord(char) < 32 or ord(char) == 127 for char in display):
                fail('variant', 'Unsupported control in an authored Grasshopper character name')
            units.append(Unit(f'message-{key}', text, speaker=display or None, order=len(units)))
            positions = tuple((start + text_node.start, start + text_node.end) for start, _ in selected_rows)
            spans.append(Span(positions, tuple(CONTROLS.findall(text))))
        return Document(self.format_id, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            fail('contract', 'Expected an original Grasshopper message document and translation mapping')
        if not translations:
            return document.raw
        baseline = self.parse(document.raw, config)
        if baseline.units != document.units:
            fail('conflict', 'Grasshopper message projection differs from its original snapshot')
        fields = {u.key: (u, span) for u, span in zip(baseline.units, baseline.state)}
        if not set(translations) <= fields.keys():
            fail('key', 'Unknown Grasshopper message ID')
        native, _, envelope = decode_projection(document.raw)
        edits = []
        for key, new in translations.items():
            unit, span = fields[key]
            if new == unit.source:
                continue
            if (type(new) is not str or not new.strip() or len(new) > 40000
                    or any(ord(c) < 32 and c not in '\r\n\t' for c in new)
                    or tuple(CONTROLS.findall(new)) != span.controls):
                fail('controls', 'Keep Grasshopper control sequences and a nonempty message', key)
            replacement = json.dumps(new, ensure_ascii=False)
            edits.extend((start, end, replacement) for start, end in span.occurrences)
        pieces, at = [], 0
        for start, end, new in sorted(edits):
            pieces.extend((native.text[at:start], new))
            at = end
        pieces.append(native.text[at:])
        return envelope + encode(native, ''.join(pieces))


class SilverCaseMessageTable(GrasshopperMessageTable):
    """Resolve duplicate keys as the Windows game's LitJson reader does."""

    format_id = 'vn_unity_container:silver-case-last-message-json'

    @staticmethod
    def validate_config(config):
        GrasshopperMessageTable.validate_config(config)
        if config['table'] != 'dic':
            fail('config', 'Select the exact Silver Case message dictionary')

    @staticmethod
    def selected_occurrences(occurrences):
        return GrasshopperMessageTable.selected_occurrences(occurrences) or occurrences[-1:]


WARD_INLINE_CHAT_FORMAT='vn_unity_container:ward-authored-inline-chat-speakers'
PREFIX=re.compile(r'^([\w.（）()・ ー]{1,34})\s*[:：]')
BREAK=re.compile(r'[\r\n]|\\[0-9]+|\\n')


def sender_prefixes(value):
    head=PREFIX.match(value.strip())
    return head[1] if head else None,tuple(
        hit[1] for line in BREAK.split(value) if (hit:=PREFIX.match(line.strip())))


class WardInlineChatSpeakerTable(GrasshopperMessageTable):
    format_id=WARD_INLINE_CHAT_FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'variant','table','native_prefix','roles'}:
            fail('config','Select a qualified Ward inline chat recipe')
        GrasshopperMessageTable.validate_config({'variant':config['variant'],'table':config['table']})
        native_prefix=config['native_prefix']
        roles=config['roles']
        if (config['table']!='MessageDic' or type(native_prefix) is not str
                or not re.fullmatch(r'[0-9a-f]{24,160}',native_prefix) or len(native_prefix)%8
                or not isinstance(roles,Mapping) or not 1<=len(roles)<=31
                or any(not re.fullmatch(r'P0[125]_EV\d{2}_\d{3}(?:_\d{3})?',key)
                       or not isinstance(row,Mapping) or set(row)!=FIELDS.keys()
                       or any(type(label) is not str or not re.fullmatch(r'[\w.（）()・ ー]{1,34}',label)
                              for label in row.values()) for key,row in roles.items())):
            fail('config','The Ward inline chat roster or native carrier is invalid')

    def parse(self,raw,config):
        baseline=super().parse(raw,config)
        native,which,_=decode_projection(raw)
        if native.prefix.hex()!=config['native_prefix']:
            fail('identity','This Ward inline chat recipe belongs to a different TextAsset')
        rows=message_rows(native.text,config['table'])
        anchors={}
        locale=next(key for key,field in FIELDS.items() if field==which)
        for key,labels in config['roles'].items():
            native_rows=rows.get(key)
            if not native_rows or any(text!=native_rows[0][1] for _,text in native_rows):
                fail('identity','The Ward inline chat row roster changed',key)
            row=json.loads(native_rows[0][1])
            if row['chrName'] or not any(
                head==labels[lang] and set(inline)=={labels[lang]}
                for lang,field in FIELDS.items()
                for head,inline in (sender_prefixes(row[field]),)):
                fail('identity','The Ward chat sender no longer has a literal source witness',key)
            anchors[f'message-{key}']=labels[locale]
        return replace(baseline,units=tuple(
            replace(unit,speaker=anchors[unit.key]) if unit.key in anchors else unit
            for unit in baseline.units))


WARD_COMPOUND_FORMAT = 'vn_unity_container:ward-authored-compound-chat'
WARD_COMPOUND_BASE = WardInlineChatSpeakerTable()


def sender_spans(text):
    starts = [0, *(token.end() for token in BREAK.finditer(text))]
    labels = []
    for offset in starts:
        line = text[offset:]
        begin = offset + len(line) - len(line.lstrip(' \t'))
        if label := PREFIX.match(text[begin:]):
            labels.append((begin, begin + label.end(), label[1]))
    return tuple((start, body, labels[index + 1][0] if index + 1 < len(labels) else len(text), speaker)
                 for index, (start, body, speaker) in enumerate(labels))


def reassemble(text, spans, replacements):
    pieces, at = [], 0
    for (_, begin, end, _), replacement in zip(spans, replacements, strict=True):
        pieces.extend((text[at:begin], replacement))
        at = end
    pieces.append(text[at:])
    return ''.join(pieces)


class WardCompoundChat:
    format_id = WARD_COMPOUND_FORMAT
    version = '1.0.0'
    api_version = 1

    @staticmethod
    def validate_config(config):
        WardCompoundChat._base_config(config)

    @staticmethod
    def _base_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant', 'table', 'native_prefix', 'roles', 'compound'}:
            fail('config', 'Select a qualified native Ward compound chat roster')
        base = {key:value for key, value in config.items() if key != 'compound'}
        WARD_COMPOUND_BASE.validate_config(base)
        rows = config['compound']
        if not isinstance(rows, Mapping) or not 1 <= len(rows) <= 39 or rows.keys() & base['roles'].keys():
            fail('config', 'Invalid compound chat row roster')
        for key, row in rows.items():
            if (type(key) is not str or not 1 <= len(key) <= 70
                    or not isinstance(row, Mapping) or set(row) != set(FIELDS)):
                fail('config', 'Compound chat rows need both source branches')
            for labels in row.values():
                if (not isinstance(labels, (tuple,list)) or not 2 <= len(labels) <= 64
                        or any(type(label) is not str or PREFIX.fullmatch(label + ':') is None for label in labels)):
                    fail('config', 'Every compound sender needs an authored label')
        return base

    def _project(self, raw, config):
        base = self._base_config(config)
        original = WARD_COMPOUND_BASE.parse(raw, base)
        native, selected, _ = decode_projection(raw)
        locale = next(language for language, field in FIELDS.items() if field == selected)
        native_rows = message_rows(native.text, config['table'])
        compounds = {f'message-{key}':labels for key, labels in config['compound'].items()}
        if not set(compounds) <= {unit.key for unit in original.units}:
            fail('identity', 'An authored compound chat row is absent')
        splits = {}
        units = []
        for unit in original.units:
            if unit.key not in compounds:
                units.append(replace(unit, order=len(units)))
                continue
            native_key = unit.key.removeprefix('message-')
            values = {raw_row for _, raw_row in native_rows[native_key]}
            if len(values) != 1 or unit.speaker or json.loads(next(iter(values)))['chrName']:
                fail('identity', 'Unexpected native speaker in a compound message', unit.key)
            ranges = sender_spans(unit.source)
            labels = tuple(label for _, _, _, label in ranges)
            if labels != tuple(compounds[unit.key][locale]):
                fail('identity', 'The compound chat sender order differs from stock', unit.key)
            records = []
            for index, (_, start, end, speaker) in enumerate(ranges, start=1):
                key = f'{unit.key}.sender.{index:02d}'
                text = unit.source[start:end]
                if not text.strip():
                    fail('identity', 'An authored compound chat segment is empty', key)
                units.append(replace(unit, key=key, source=text, speaker=speaker, order=len(units)))
                records.append(key)
            splits[unit.key] = unit.source, ranges, tuple(records)
        return original, splits, Document(self.format_id, raw, tuple(units), None)

    def parse(self, raw, config):
        return self._project(raw, config)[2]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(translations, Mapping):
            fail('contract', 'Compound chat export needs the original projection and translation mapping')
        original, splits, canonical = self._project(document.raw, config)
        if document.units != canonical.units:
            fail('conflict', 'Compound chat projection differs from its original snapshot')
        known = {unit.key:unit.source for unit in canonical.units}
        if not set(translations) <= known.keys():
            fail('key', 'Unknown compound chat segment')
        changed = dict(translations)
        for key, (body, ranges, segments) in splits.items():
            if not any(segment in changed for segment in segments):
                continue
            updated = [changed.pop(segment, known[segment]) for segment in segments]
            for name, value in zip(segments, updated, strict=True):
                if (type(value) is not str or not value.strip() or len(value) > 40000
                        or CONTROLS.findall(value) != CONTROLS.findall(known[name])):
                    fail('controls', 'Retain the native controls in this authored chat segment', name)
            joined = reassemble(body, ranges, updated)
            if ([span[-1] for span in sender_spans(joined)] != [span[-1] for span in ranges]
                    or CONTROLS.findall(joined) != CONTROLS.findall(body)):
                fail('controls', 'The original chat sender boundaries must remain intact', key)
            changed[key] = joined
        return WARD_COMPOUND_BASE.render(original, changed, {key:value for key,value in config.items() if key != 'compound'})


from hashlib import sha256

ENCLOSED_BASE = WardCompoundChat()
ENCLOSED_END = re.compile(r'[\r\n]|\\n')


def enclosed_token(labels):
    return sha256(json.dumps(labels, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def enclosed_parts(source, descriptor):
    marks = sender_spans(source)
    skip = descriptor['metadata']
    if enclosed_token([m[3] for m in marks]) != descriptor['labels'] or len(marks) <= skip:
        fail('identity','The source header and speaker sequence must be retained')
    intervals = []
    cursor = 0

    def add(a,b,actor):
        if actor is None:
            clean = CONTROLS.sub(lambda m: ' '*len(m[0]),source[a:b])
            left,right = len(clean)-len(clean.lstrip()),len(clean.rstrip())
            if left>=right:
                return
            a,b = a+left,a+right
        if CONTROLS.sub('',source[a:b]).strip():
            intervals.append((a,b,actor))
        elif actor:
            fail('identity','Missing authored message body')

    for pos,begin,stop,actor in marks[:skip]:
        add(cursor,pos,None)
        cursor = begin
    for pos,begin,stop,actor in marks[skip:]:
        add(cursor,pos,None)
        cut = ENCLOSED_END.search(source,begin,stop)
        cursor = cut.start() if cut else stop
        add(begin,cursor,actor)
    add(cursor,len(source),None)
    return intervals


class WardEnclosedSenderLines:
    format_id = 'vn_unity_container:ward-enclosed-sender-lines'
    api_version = 1
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'base','enclosed'}:
            fail('config','Missing separate chat line roster')
        base = config['base']
        ENCLOSED_BASE.validate_config(base)
        roster = config['enclosed']
        if (not isinstance(roster,Mapping) or not 1<=len(roster)<=15 or
                roster.keys() & (base['roles'].keys() | base['compound'].keys())):
            fail('config','Inconsistent line membership')
        for key,row in roster.items():
            if (not isinstance(key,str) or not re.fullmatch(r'P0[125]_EV\d{2}_\d{3}(?:_\d{3})?',key) or
                    not isinstance(row,Mapping) or row.keys()!=FIELDS.keys()):
                fail('config','Invalid enclosed source roster')
            for info in row.values():
                if (not isinstance(info,Mapping) or set(info)!={'labels','metadata'} or
                        type(info['metadata']) is not int or info['metadata'] not in (0,3) or
                        type(info['labels']) is not str or not re.fullmatch('[a-f0-9]{64}',info['labels'])):
                    fail('config','Invalid enclosed source witness')

    def _project(self,raw,config):
        self.validate_config(config)
        base = ENCLOSED_BASE.parse(raw,config['base'])
        native,field,_ = decode_projection(raw)
        locale = next(loc for loc,key in FIELDS.items() if key==field)
        rows = message_rows(native.text,'MessageDic')
        units,plan = [],{}
        for u in base.units:
            key = u.key.removeprefix('message-')
            if key not in config['enclosed']:
                units.append(replace(u,order=len(units)))
                continue
            if u.speaker or any(json.loads(t)['chrName']!='' for _,t in rows[key]):
                fail('identity','An enclosed chat cannot override a native actor')
            spans = enclosed_parts(u.source,config['enclosed'][key][locale])
            names=[]
            for n,(a,b,actor) in enumerate(spans,1):
                name=f'{u.key}.line.{n:03d}'
                names.append(name)
                units.append(replace(u,key=name,source=u.source[a:b],speaker=actor,order=len(units)))
            plan[u.key]=(u.source,spans,names)
        if len(plan)!=len(config['enclosed']) or len({u.key for u in units})!=len(units):
            fail('identity','Missing or ambiguous source row')
        return base,plan,Document(self.format_id,raw,tuple(units),None)

    def parse(self,raw,config):
        return self._project(raw,config)[2]

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=self.format_id or not isinstance(translations,Mapping):
            fail('contract','Expected the original projected document')
        base,plan,original=self._project(document.raw,config)
        if original.units!=document.units:
            fail('conflict','The projected unit roster changed')
        edits=dict(translations)
        expected={u.key:u for u in document.units}
        if not edits.keys()<=expected.keys():
            fail('key','Unknown projected key')
        for key,(source,spans,names) in plan.items():
            if not edits.keys() & set(names):
                continue
            tail,joined=0,[]
            for (a,b,actor),name in zip(spans,names,strict=True):
                value=edits.pop(name,source[a:b])
                if (type(value) is not str or len(value)>40000 or
                        not CONTROLS.sub('',value).strip() or
                        CONTROLS.findall(value)!=CONTROLS.findall(source[a:b])):
                    fail('controls','Retain all inline controls and the message body')
                joined.extend((source[tail:a],value))
                tail=b
            edits[key]=''.join(joined)+source[tail:]
        output=ENCLOSED_BASE.render(base,edits,config['base'])
        checked=self.parse(output,config)
        if checked.units!=tuple(replace(u,source=translations.get(u.key,u.source)) for u in document.units):
            fail('conflict','The edit moved the authored speaker boundaries')
        return output
