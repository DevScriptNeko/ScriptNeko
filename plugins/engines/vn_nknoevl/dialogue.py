# SPDX-License-Identifier: GPL-3.0-only
"""NekoNovel UTF-8 line commands with explicit name-script attribution."""
from codecs import BOM_UTF8
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_nknoevl:dialogue'
VARIANT = 'nekonovel-utf8-crlf-name-script-v1'
LIMIT = 4 * 1024**2
LINE_LIMIT = 8192
COMMAND = re.compile(r'^[ \t]*(\S+)(?:[ \t]+(.*))?$')
MESSAGE = re.compile(r'^[ \t]*(대사|대사잇기)[ \t]+([^ \t].*?)[ \t]*$')
NAME = re.compile(r'^이름\.txt[ \t]+(\S+)$')
LABEL = re.compile(r'[가-힣]{1,24}[0-9]{0,3}\Z')
ACTOR = re.compile(r'[a-z][a-z0-9_-]{0,47}\Z')
PLACEHOLDER = re.compile(r'\{\{[^{}\r\n]+\}\}')
DIALOGUE_HOOKS = frozenset({'대기', '대사새줄', '대사크기', '대사색깔', '보이스'})


def fail(code, message):
    raise FormatError(code, message)


def config(value):
    if (not isinstance(value, Mapping) or set(value) != {'variant', 'actors'}
            or value['variant'] != VARIANT or not isinstance(value['actors'], Mapping)
            or not 1 <= len(value['actors']) <= 128):
        fail('config', 'Select the qualified NekoNovel UTF-8 script and its native name labels')
    actors = dict(value['actors'])
    if any(type(label) is not str or type(actor) is not str or LABEL.fullmatch(label) is None
           or ACTOR.fullmatch(actor) is None for label, actor in actors.items()):
        fail('config', 'NekoNovel actor map requires bounded native labels and actor IDs')
    return actors


def valid(body):
    if len(body) > LINE_LIMIT or not body.strip() or body != body.strip(' \t') or '//' in body:
        return False
    if any(ord(ch) < 32 and ch != '\t' or ch in '\x7f\x85\u2028\u2029' for ch in body):
        return False
    without = PLACEHOLDER.sub('', body)
    return '{{' not in without and '}}' not in without


@dataclass(frozen=True)
class Line:
    ordinal: int
    start: int
    stop: int


class NKDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(value):
        config(value)

    def parse(self, raw, value):
        actors = config(value)
        if type(raw) is not bytes or not BOM_UTF8 == raw[:3] or not 3 < len(raw) <= LIMIT:
            fail('variant', 'NekoNovel source requires a bounded UTF-8 BOM script')
        try:
            source = raw[3:].decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'NekoNovel source is not valid UTF-8') from error
        raw_lines = source.split('\r\n')
        if any('\r' in line or '\n' in line or '\0' in line or len(line) > LINE_LIMIT for line in raw_lines):
            fail('layout', 'NekoNovel requires bounded CRLF script lines')

        active = None
        anchored = False
        messages, locations = [], []
        for ordinal, line in enumerate(raw_lines):
            trim = line.strip(' \t')
            if not trim or trim.startswith('//'):
                continue
            cmd = COMMAND.fullmatch(line)
            if cmd is None:
                active, anchored = None, False
                continue
            command, argument = cmd.groups()
            if command == '스크립트':
                selector = NAME.fullmatch(argument.strip(' \t')) if argument else None
                active = actors.get(selector[1]) if selector else None
                anchored = False
            elif command in ('대사', '대사잇기'):
                match = MESSAGE.fullmatch(line)
                if match is None or not valid(match[2]):
                    active, anchored = None, False
                    continue
                if command == '대사':
                    anchored = True
                speaker = active if anchored else None
                messages.append(Unit(f'line-{ordinal + 1:06d}', match[2], speaker=speaker, order=len(messages)))
                locations.append(Line(ordinal, *match.span(2)))
            elif command not in DIALOGUE_HOOKS:
                active, anchored = None, False
        return Document(ID, raw, tuple(messages), tuple(locations))

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'NekoNovel render requires a source snapshot and replacement mapping')
        baseline = self.parse(document.raw, value)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'NekoNovel source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'NekoNovel replacement references an unknown dialogue command')

        raw_lines = baseline.raw[3:].decode('utf-8').split('\r\n')
        changed = False
        for unit, line in zip(baseline.units, baseline.state, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if type(target) is not str or not valid(target) or PLACEHOLDER.findall(target) != PLACEHOLDER.findall(unit.source):
                fail('literal', 'NekoNovel targets must remain single-line text with original variable markers')
            original = raw_lines[line.ordinal]
            raw_lines[line.ordinal] = original[:line.start] + target + original[line.stop:]
            changed = True
        if not changed:
            return baseline.raw
        try:
            output = BOM_UTF8 + '\r\n'.join(raw_lines).encode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'NekoNovel target cannot be represented in UTF-8') from error
        fresh = self.parse(output, value)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'NekoNovel readback differs in text or speaker mapping')
        return output
