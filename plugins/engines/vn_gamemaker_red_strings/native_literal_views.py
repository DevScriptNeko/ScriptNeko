# SPDX-License-Identifier: GPL-3.0-only
"""BOM-preserving UTE and percent-table prose with immutable native syntax.

These are separate variants from the historical whole-row table codec. No
command is executed and no wrapping or cached layout is synthesized.
"""
from dataclasses import dataclass, replace
import re
from scriptneko.sdk import Document, Unit, FormatError
from . import preformat_literals as literal
from .native_safety import configuration, mapping, same
from .native_dialogue_choices import NativeDialogue

MAX_BYTES = 16 * 1024**2
ROW = re.compile(r'%([A-Za-z0-9_.-]{1,120})%\t([^\r\n]*)')
LINE = re.compile(r'[^\r\n]*(?:\r\n|\r|\n|$)')


@dataclass(frozen=True)
class State:
    text: str
    spans: tuple


class NativeLiteralView:
    api_version, version = 1, '1.0.0'
    mode = None

    def validate_config(self, config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Unstable native literal configuration') from error
        if value != {'variant': self.variant}:
            literal.fail('config', 'Select the exact native literal view')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            literal.fail('limit', 'Native literal source exceeds16MiB')
        try:
            text = raw.decode('utf8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Expected native UTF-8 text') from error
        base = 1 if text.startswith('\ufeff') else 0
        units, spans = [], []
        def add(value, start, prefix):
            if not value:
                return
            doc = literal.parse(value.encode('utf8'))
            for unit, span in zip(doc.units, doc.state, strict=True):
                units.append(Unit(prefix + unit.key, unit.source, speaker=unit.speaker, order=len(units)))
                spans.append((start + span.start, start + span.end))
            if len(units) > 100000:
                literal.fail('limit', 'Too many native literal runs')
        if self.mode == 'ute':
            if len(raw) > literal.MAX_BYTES:
                literal.fail('limit', 'Native UTE exceeds512KiB')
            add(text[base:], base, '')
        else:
            known = set()
            for line in LINE.finditer(text, base):
                body = line.group().rstrip('\r\n')
                if not body.strip(' \t'):
                    continue
                match = ROW.fullmatch(body)
                if match is None or match[1] in known:
                    literal.fail('structure', 'Expected unique percent-key TAB rows')
                known.add(match[1])
                add(match[2], line.start() + match.start(2), match[1] + '/')
            if not known:
                literal.fail('structure', 'Empty native percent table')
        return Document(self.format_id, raw, tuple(units), State(text, tuple(spans)))

    @staticmethod
    def template(doc):
        parts, position = [], 0
        for start, end in doc.state.spans:
            parts.append(doc.state.text[position:start]); position = end
        parts.append(doc.state.text[position:])
        return tuple(parts), tuple((u.key, u.speaker) for u in doc.units)

    def render(self, document, translations, config):
        if type(document) is not Document:
            literal.fail('snapshot', 'Expected a native literal snapshot')
        original = self.parse(document.raw, config)
        if not same(document, original):
            literal.fail('snapshot', 'Native literal snapshot changed')
        try:
            changes = mapping(translations, 100000)
        except ValueError as error:
            raise FormatError('mapping', 'Unstable native literal targets') from error
        known = {u.key for u in original.units}
        if (not same(document, original) or set(changes) - known
                or any(not literal.plain(v) or v != v.strip() for v in changes.values())):
            literal.fail('literal', 'Only known native literal runs without new controls may be edited')
        parts, position = [], 0
        for unit, (start, end) in zip(original.units, original.state.spans, strict=True):
            parts.extend((original.state.text[position:start], changes.get(unit.key, unit.source)))
            position = end
        result = ''.join((*parts, original.state.text[position:])).encode('utf8')
        fresh = self.parse(result, config)
        if (self.template(original) != self.template(fresh)
                or [(u.key, u.source, u.speaker) for u in fresh.units]
                != [(u.key, changes.get(u.key, u.source), u.speaker) for u in original.units]
                or not same(document, original)):
            literal.fail('metadata', 'Native literal edit changed immutable structure')
        return result


class NativeUteLiterals(NativeDialogue):
    mode = 'ute'
    allow_bom = True
    include_choices = False
    format_id = 'vn_gamemaker_red_strings:native-ute-literal-runs'
    variant = 'red-strings-native-utf8-bom-ute-literal-runs-v1'


class NativeTableLiterals(NativeLiteralView):
    mode = 'table'
    format_id = 'vn_gamemaker_red_strings:native-table-literal-runs'
    variant = 'red-strings-native-percent-table-literal-runs-v1'


@dataclass(frozen=True)
class LinkedState:
    prefix: bytes
    inner: Document


class NativeLinkedTableLiterals(NativeTableLiterals):
    format_id = 'vn_gamemaker_red_strings:native-linked-table-literal-runs'
    variant = 'red-strings-native-linked-percent-table-literal-runs-v1'

    def parse(self, raw, config):
        from .scene_table import split
        self.validate_config(config)
        prefix, links, native = split(raw)
        codec = NativeTableLiterals()
        inner = codec.parse(native, {'variant': codec.variant})
        rows = {u.key.split('/', 1)[0] for u in inner.units}
        if set(links) - rows:
            literal.fail('metadata', 'Native actor links reference an absent literal row')
        units = tuple(replace(u, speaker=links.get(u.key.split('/', 1)[0], u.speaker)) for u in inner.units)
        return Document(self.format_id, raw, units, LinkedState(prefix, inner))

    def render(self, document, translations, config):
        if type(document) is not Document:
            literal.fail('snapshot', 'Expected a linked native literal snapshot')
        fresh = self.parse(document.raw, config)
        if not same(document, fresh):
            literal.fail('snapshot', 'Native linked literal snapshot changed')
        try:
            changes = mapping(translations, 100000)
        except ValueError as error:
            raise FormatError('mapping', 'Unstable linked literal targets') from error
        if not same(document, fresh):
            literal.fail('snapshot', 'Native linked snapshot changed during callbacks')
        codec = NativeTableLiterals()
        native = codec.render(fresh.state.inner, changes, {'variant': codec.variant})
        result = fresh.state.prefix + native
        after = self.parse(result, config)
        if [(u.key, u.source, u.speaker) for u in after.units] != [(u.key, changes.get(u.key, u.source), u.speaker) for u in fresh.units]:
            literal.fail('metadata', 'Native actor links changed after rendering')
        return result
