# SPDX-License-Identifier: GPL-3.0-only
"""Edit subject and message literals in the installed Until Then mail database."""
from collections.abc import Mapping
from dataclasses import dataclass
from codecs import BOM_UTF8
import json
import re

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans


FORMAT = 'vn_until_then_mail:message-database'
CONFIG = {'variant':'until-then-pck-mail-utf8-v1'}
MAX_BYTES = 128 * 1024
MAX_VALUE = 16 * 1024
FIELDS = ('subject','body')
CONTROL = re.compile(r'\[[^\[\]\n]{1,192}\]|<[^<>\n]{1,192}>|\{[^{}\n]{1,120}\}')


@dataclass(frozen=True)
class Span:
    start: int
    end: int


def read_native(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise FormatError('limit', 'Expected one bounded Until Then mail database')
    try:
        return raw.decode('utf-8-sig','strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'Until Then mail requires UTF-8') from error


class UntilThenMail:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config) != CONFIG:
            raise FormatError('config','Select the reviewed Until Then mail database layout')

    def parse(self,raw,config):
        self.validate_config(config)
        text = read_native(raw)
        root = parse_json_spans(text)
        if root.kind != 'object' or not 1 <= len(root.value) <= 128:
            raise FormatError('layout','Expected native mail records by ID')
        units, spans = [], []
        for identity, record in root.value.items():
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',identity) or record.kind != 'object':
                raise FormatError('layout','Unsupported native mail record identifier')
            sender = json_literal(json_field(record,'sender_name'))
            source_address = json_literal(json_field(record,'sender_email'))
            timestamp = json_field(record,'timestamp')
            if sender is None or source_address is None or timestamp is None or timestamp.kind != 'number':
                raise FormatError('layout','Expected the original mail author and timestamp fields')
            for field in FIELDS:
                node = json_field(record,field)
                value = json_literal(node)
                if value is None or len(value.encode('utf-8')) > MAX_VALUE or '\x00' in value:
                    raise FormatError('layout','Unsupported native mail display field')
                if value.strip():
                    units.append(Unit(f'mail/{identity}/{field}',value,speaker=sender or None,order=len(units)))
                    spans.append(Span(node.start,node.end))
        return Document(FORMAT,raw,tuple(units),tuple(spans))

    def render(self,document,replacements,config):
        if type(document) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('contract','Mail editing requires a document and its replacement mapping')
        baseline = self.parse(document.raw,config)
        if baseline != document or baseline.state != document.state:
            raise FormatError('snapshot','Mail document changed since import')
        changes = dict(replacements)
        known = {unit.key for unit in baseline.units}
        if changes.keys()-known:
            raise FormatError('key','Unknown mail field')
        source = read_native(baseline.raw)
        parts = []
        previous = 0
        for unit, span in zip(baseline.units,baseline.state,strict=True):
            target = changes.get(unit.key,unit.source)
            if target == unit.source:
                continue
            if (type(target) is not str or not target.strip() or '\x00' in target
                    or CONTROL.findall(target) != CONTROL.findall(unit.source)):
                raise FormatError('text','Mail replacements must preserve native markup')
            try:
                if len(target.encode('utf-8','strict')) > MAX_VALUE:
                    raise FormatError('limit','Mail translation exceeds the native literal bound')
            except UnicodeError as error:
                raise FormatError('encoding','Mail translation requires valid Unicode') from error
            parts.extend((source[previous:span.start],json.dumps(target,ensure_ascii=False)))
            previous = span.end
        if not parts:
            return baseline.raw
        prefix = BOM_UTF8 if baseline.raw.startswith(BOM_UTF8) else b''
        result = prefix + (''.join(parts) + source[previous:]).encode('utf-8')
        fresh = self.parse(result,config)
        if [(u.key,u.source,u.speaker) for u in fresh.units] != [
                (u.key,changes.get(u.key,u.source),u.speaker) for u in baseline.units]:
            raise FormatError('verify','Mail readback changed an identity, author or translated value')
        return result


def setup(context):
    context.register_format(UntilThenMail())
