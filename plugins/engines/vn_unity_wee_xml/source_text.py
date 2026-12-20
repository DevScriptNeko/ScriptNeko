# SPDX-License-Identifier: GPL-3.0-only
"""WEE HD line literals adjacent to immutable bracketed engine calls."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from xml.etree import ElementTree

from scriptneko.sdk import Document, FormatError, Unit
from .exact_tips import canonical as tip_signature, project as project_tips
from . import wee_xml
from .percent_rows import CONFIG as BASE, WeeHdNumericPercentRows, tokens
from .route_rows import WeeHdLocaleRows
from .textasset_v17 import decode, encode


ID = 'vn_unity_wee_xml:hd-native-display-text'
CONFIG = {'variant': 'wee-hd-native-display-text-segments-v1'}
CONFIG3 = {'variant': 'wee-hd-native-display-text-episode3-v1'}
CALL = re.compile(rb'\[[^\[\]\t\r\n]{1,4096}\]\]?')
COMMANDS = frozenset(('playse', 'fadeinse', 'fadeoutse', 'stopse', 'fadeoutbgm',
                      'fadein_image', 'fadeout_image', 'shake_image', 'change_backimage',
                      'quake', 'trans', 'move', 'wait', 'tips', 'endtips', 'l', 'r',
                      'フラッシュ_nosync', 'ハガナ', 'red'))
EPISODE3_COMMANDS = frozenset(('font','resetfont','bgm','se','ev'))
ATTRIBUTE = re.compile(r'(?:[A-Za-z_][A-Za-z0-9_]*|すくみ)(?:=(?:"[^"\[\]\r\n]*"|[^"\[\] =\r\n\t]+))?(?: +|$)')
EPISODE3_ATTRIBUTE = re.compile(ATTRIBUTE.pattern.replace('[A-Za-z0-9_]*', r'\w*', 1))
PERCENT_WITH_RIGHT_TEXT = re.compile(r'([0-9]+(?:[.,][0-9]+)?)([   ]?)%')


@dataclass(frozen=True)
class Literal:
    key: str
    row: str
    value: str
    speaker: str | None
    start: int
    end: int
    variant: str = 'script'


@dataclass(frozen=True)
class ProtectedRow:
    row: str
    immutable: tuple[bytes, ...]
    literals: tuple[Literal, ...]


def fragment(data):
    return ElementTree.fromstring(b'<literal>' + data + b'</literal>').text or ''


def checked_call(raw, *, episode3=False):
    text = fragment(raw)
    if text.endswith(']]'):
        text = text[:-1]
    if not text.startswith('[') or not text.endswith(']') or '[' in text[1:] or ']' in text[:-1]:
        return False
    label, _, parameters = text[1:-1].partition(' ')
    if label not in COMMANDS and (not episode3 or label not in EPISODE3_COMMANDS):
        return False
    pos = 0
    while pos < len(parameters):
        matcher = EPISODE3_ATTRIBUTE if episode3 else ATTRIBUTE
        match = matcher.match(parameters, pos)
        if match is None:
            return False
        pos = match.end()
    return True


def stable_literal(value):
    return (bool(value) and bool(value.strip()) and value == value.strip(' \t')
            and value[0] not in '@;*\\【'
            and tokens(value) is not None)


def qualify_row(row, xml, *, episode3=False):
    raw = xml[row.start:row.end]
    candidates = tuple(CALL.finditer(raw))
    leading_tip = (episode3 and bool(candidates) and candidates[0].start() == 0
                   and candidates[0][0].startswith(b'[tips ')
                   and any(mark[0] == b'[endtips]' for mark in candidates[1:]))
    if not candidates or (candidates[0].start() == 0 and not leading_tip) or len(candidates) > 32:
        return None
    parts, immutable, literals = [], [], []
    cursor = 0
    for match in candidates:
        parts.append((cursor, match.start()))
        cursor = match.end()
    parts.append((cursor, len(raw)))
    first = parts[0]
    try:
        if not leading_tip and raw[first[0]:first[1]].lstrip(b' \t')[:1] in (b'@', b';', b'*', b'\\', b''):
            return None
        if not all(checked_call(match[0], episode3=episode3) for match in candidates):
            return None
        preserve_from = 0
        for ordinal, (begin, end) in enumerate(parts, 1):
            part = raw[begin:end]
            if b'[' in part or b']' in part:
                return None
            if not part.strip():
                continue
            left = begin + (len(part) - len(part.lstrip(b' \t')))
            right = begin + len(part.rstrip(b' \t'))
            value = fragment(raw[left:right])
            if text_signature(value,'script',episode3=episode3) is None:
                return None
            immutable.append(raw[preserve_from:left])
            preserve_from = right
            key = f'{row.key}-literal-{ordinal:02d}'
            literals.append(Literal(key, row.key, value, row.speaker, row.start + left, row.start + right))
    except (ElementTree.ParseError, UnicodeError):
        return None
    immutable.append(raw[preserve_from:])
    return ProtectedRow(row.key, tuple(immutable), tuple(literals)) if literals else None


def text_signature(value, variant, *, episode3=False):
    if variant == 'tip':
        return tip_signature(value)
    if variant == 'literal-prefix':
        signs = r'[#~$]' if episode3 else r'[#~]'
        normalized = re.sub(signs, 'P', value) if type(value) is str else value
        return (tokens(normalized), tuple(re.findall(signs, value))) if type(normalized) is str and stable_literal(normalized) else None
    if episode3:
        if type(value) is not str or not stable_literal(value.replace('%','P').replace('$','P')):
            return None
        numbers = tuple(PERCENT_WITH_RIGHT_TEXT.findall(value))
        return (numbers, value.count('$')) if len(numbers) == value.count('%') else None
    return tokens(value) if type(value) is str and stable_literal(value) else None


def qualify_unformatted_text(row, xml, *, episode3=False):
    raw = xml[row.start:row.end]
    if '[' in row.value or ']' in row.value:
        return None
    head, separator, _ = raw.partition(b'\n')
    if separator and '\n' not in row.value:
        return None
    if '\n' in row.value and not separator:
        return None
    lower = len(head) - len(head.lstrip(b' \t'))
    if head[lower:lower+1] == b'\\':
        if not row.value.startswith('\\'):
            return None
        lower += len(head[lower:]) - len(head[lower:].lstrip(b'\\'))
        if head[lower:lower+1] == b'*':
            lower += 1
    upper = len(head.rstrip(b' \t\r'))
    if lower >= upper:
        return None
    try:
        value = fragment(raw[lower:upper])
    except ElementTree.ParseError:
        return None
    if text_signature(value, 'literal-prefix', episode3=episode3) is None:
        return None
    key = f'{row.key}-literal-01'
    span = Literal(key, row.key, value, row.speaker, row.start + lower, row.start + upper, 'literal-prefix')
    return ProtectedRow(row.key, (raw[:lower], raw[upper:]), (span,))


def get_rows(native, cancellation, *, episode3=False):
    normalized, witness, settings = WeeHdLocaleRows.normalize(native)
    xml = decode(normalized).text.encode('utf8')
    rows = wee_xml.parse(xml, settings['language'], cancellation.check,
                         admit=lambda value: '[' in value or ']' in value)
    protected = [result for row in rows if (result := qualify_row(row, xml, episode3=episode3)) is not None]
    for tip in project_tips(native, episode3=episode3):
        spans = tuple(Literal(f'{tip.row}-literal-{index:02d}', tip.row, span.text, None,
                              span.start, span.end, 'tip')
                      for index, span in enumerate(tip.spans, 1))
        protected.append(ProtectedRow(tip.row, tip.immutable, spans))
    source = decode(normalized)
    if source.prefix != b'\x08\x00\x00\x00tipsdata':
        allowed = {'#', '~', '\n', '\\'}
        if episode3:
            allowed.add('$')
        extras = wee_xml.parse(xml, settings['language'], cancellation.check,
                               admit=lambda value: bool(set(value) & allowed))
        for row in extras:
            extension = qualify_unformatted_text(row, xml, episode3=episode3)
            if extension is not None:
                protected.append(extension)
    protected.sort(key=lambda row: row.row)
    assert len({row.row for row in protected}) == len(protected)
    return witness, tuple(protected)


class WeeHdNativeDisplayText(WeeHdNumericPercentRows):
    format_id = ID

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) not in (CONFIG, CONFIG3):
            raise FormatError('config', 'Select the qualified WEE HD scene literal variant')

    def parse(self, raw, config):
        self.validate_config(config)
        stock = WeeHdNumericPercentRows(self.cancellation).parse(raw, BASE)
        witness, protected = get_rows(raw, self.cancellation, episode3=dict(config)==CONFIG3)
        literals = {unit.key: (unit.source, unit.speaker) for unit in stock.units}
        for row in protected:
            assert row.row not in literals
            literals.update((part.key, (part.value, part.speaker)) for part in row.literals)
        units = tuple(Unit(key, value, speaker=speaker, order=order)
                      for order, (key, (value, speaker)) in enumerate(sorted(literals.items())))
        return Document(ID, raw, units, (witness, protected))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected a native WEE HD document and replacement mapping')
        without_edits = self.parse(document.raw, config)
        if without_edits != document or without_edits.state != document.state:
            raise FormatError('snapshot', 'The source WEE HD scene identity differs')
        if set(translations) - {unit.key for unit in without_edits.units}:
            raise FormatError('key', 'Replace only identified native WEE HD literal keys')

        stock = WeeHdNumericPercentRows(self.cancellation)
        standard = {key: value for key, value in translations.items() if '-literal-' not in key}
        if any(type(value) is str and value.startswith('【') for value in standard.values()):
            raise FormatError('controls', 'New leading dialogue speaker label syntax is forbidden')
        native = stock.render(stock.parse(document.raw, BASE), standard, BASE)
        container = decode(native)
        xml = container.text.encode('utf8')
        prior_witness, prior_rows = without_edits.state
        _, protected = get_rows(native, self.cancellation, episode3=dict(config)==CONFIG3)
        parts, start = [], 0
        for row in protected:
            for literal in row.literals:
                self.cancellation.check()
                value = translations.get(literal.key, literal.value)
                if value == literal.value:
                    continue
                retained = text_signature(value, literal.variant, episode3=dict(config)==CONFIG3)
                if retained is None or retained != text_signature(literal.value, literal.variant, episode3=dict(config)==CONFIG3):
                    raise FormatError('controls', 'Preserve original scene calls, numeric tokens and boundary whitespace')
                parts.extend((xml[start:literal.start], value.replace('&', '&amp;').encode('utf8')))
                start = literal.end
        if parts:
            parts.append(xml[start:])
            rebuilt = b''.join(parts)
            if len(rebuilt) > wee_xml.MAX_XML:
                raise FormatError('limit', 'Scene replacements exceed the native document extent')
            native = encode(container, rebuilt.decode('utf8'))
        fresh = self.parse(native, config)
        witness, rows = fresh.state
        if (prior_witness != witness
                or tuple((row.row, row.immutable) for row in prior_rows) != tuple((row.row, row.immutable) for row in rows)
                or tuple((u.key, translations.get(u.key, u.source), u.speaker) for u in without_edits.units)
                   != tuple((u.key, u.source, u.speaker) for u in fresh.units)):
            raise FormatError('projection', 'Scene replacement changed original controls or selected unit identity')
        return native
