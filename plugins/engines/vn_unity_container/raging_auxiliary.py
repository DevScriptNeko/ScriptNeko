# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Raging Loop display spans with immutable routing and save controls."""

from dataclasses import dataclass
import re
import unicodedata

from .freeze import mapping as capture
from .simple_textasset import decode, encode
from scriptneko.sdk import Document, FormatError, Unit

FORMAT_ID = 'vn_unity_container:raging-loop-auxiliary'
VERSION = '1.0.0'
VARIANT = 'raging-loop-steam-648100-build-4422698-auxiliary-v1'
MODE_KEYS = {'bonus', 'keylist', 'choices'}
CHOICES = re.compile(r'#(Select|SelectLimited)\(([1-9][0-9]?),([^\r\n]*)\)')
BONUS = re.compile(r'Bonus(?:0[1-9]|1[0-79]|2[0-9]|30)', re.I)
MAX_SCRIPT = 4 * 1024**2
MAX_LINES = 150_000
MAX_TARGET = 8192
PADDING = ' \t\u3000'
UNSAFE_CATEGORIES = {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'}
DISPLAY_MARKUP = frozenset('%#{}<>\\')


@dataclass(frozen=True, slots=True)
class Span:
    key: str
    start: int
    stop: int


def config_for(mode, locale):
    return {'variant': VARIANT, 'mode': mode, 'locale': locale}


def _config(config):
    try:
        value = capture(config, 3)
    except ValueError as error:
        raise FormatError('config', 'Invalid Raging Loop auxiliary configuration') from error
    if (set(value) != {'variant', 'mode', 'locale'} or value['variant'] != VARIANT
            or type(value['mode']) is not str or value['mode'] not in MODE_KEYS
            or value['locale'] not in ('en', 'ja')
            or value['mode'] == 'bonus' and value['locale'] != 'en'):
        raise FormatError('config', 'Select the verified Raging Loop auxiliary mode and language')
    return value['mode'], value['locale']


def _safe(value):
    return (0 < len(value) <= MAX_TARGET and value == value.strip(PADDING)
            and not DISPLAY_MARKUP.intersection(value)
            and all(unicodedata.category(char) not in UNSAFE_CATEGORIES for char in value))


def _choice_read(value, locale):
    value = value.replace('@s', ' ' if locale == 'en' else '\u3000')
    if locale == 'en':
        value = value.replace('@c', ',')
    return value if '@' not in value else None


def _choice_write(value, locale):
    if '@' in value or locale == 'ja' and ',' in value:
        raise FormatError('literal', 'Choice label would change native argument framing')
    if locale == 'en':
        return value.replace(',', '@c')
    return value


def _literal_spans(native, mode, locale):
    name = native.prefix[4:4 + int.from_bytes(native.prefix[:4], 'little')].decode('utf8')
    if mode == 'bonus' and not BONUS.fullmatch(name) or mode == 'keylist' and name.lower() != 'keylist':
        raise FormatError('role', 'Unexpected native TextAsset role')
    delimiter = '%,' if locale == 'en' else ','
    units, spans = [], []

    def add(key, base, raw, choice=False):
        trimmed = raw.strip(PADDING)
        display = _choice_read(trimmed, locale) if choice else trimmed
        if not display or not _safe(display):
            return
        start = base + len(raw) - len(raw.lstrip(PADDING))
        spans.append(Span(key, start, start+len(trimmed)))
        units.append(Unit(key, display, order=len(units)))

    offset = 0
    for row, line in enumerate(native.text.split('\r\n'),1):
        if row > MAX_LINES or '\r' in line or '\n' in line:
            raise FormatError('frame', 'Unverified Raging Loop physical row boundaries')
        if mode == 'bonus' and not line.startswith(('//','#')):
            prefix = 2 if line.startswith('%r') else 0
            add(f'bonus-{row:06}',offset+prefix,line[prefix:])
        elif mode == 'keylist' and line:
            fields = line.split(delimiter)
            if len(fields)!=3 or not re.fullmatch(r'[0-9]{1,4}',fields[0]):
                raise FormatError('frame', 'Unexpected Raging Loop Keylist metadata')
            start = offset + len(fields[0]) + len(delimiter)
            add(f'key-title-{row:06}',start,fields[1])
            add(f'key-body-{row:06}',start+len(fields[1])+len(delimiter),fields[2])
        elif mode == 'choices':
            command = CHOICES.fullmatch(line)
            if command:
                limited = command[1]=='SelectLimited'
                fields = command[3].split(',')
                count = int(command[2])
                stride = 2 if limited else 1
                if len(fields)!=stride*count:
                    raise FormatError('frame', 'Unexpected Raging Loop choice arity')
                start = offset + command.start(3)
                for col, field in enumerate(fields):
                    if col%stride==0:
                        add(f'choice-{row:06}-{col//stride+1:02}',start,field,True)
                    start += len(field)+1
        offset += len(line)+2
    return tuple(units), tuple(spans)


class RagingLoopAuxiliary:
    api_version = 1
    format_id = FORMAT_ID
    version = VERSION

    @staticmethod
    def validate_config(config):
        _config(config)

    def parse(self, raw, config):
        mode, locale = _config(config)
        native = decode(raw,max_script=MAX_SCRIPT)
        units, spans = _literal_spans(native,mode,locale)
        return Document(FORMAT_ID,raw,units,spans)

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot', 'Raging Loop auxiliary writer needs a parsed document')
        baseline = self.parse(document.raw,config)
        if document != baseline:
            raise FormatError('snapshot', 'Stale Raging Loop auxiliary document')
        try:
            targets = capture(translations,MAX_LINES)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid Raging Loop auxiliary targets') from error
        if document != baseline:
            raise FormatError('snapshot', 'Document changed during auxiliary target capture')
        if targets.keys()-{unit.key for unit in baseline.units}:
            raise FormatError('unknown_key', 'Unknown Raging Loop auxiliary field')
        mode, locale = _config(config)
        for value in targets.values():
            if type(value) is not str or not _safe(value) or mode=='bonus' and value.startswith('//') or mode=='keylist' and locale=='ja' and ',' in value:
                raise FormatError('literal', 'Display target would change native routing or controls')
        native = decode(baseline.raw,max_script=MAX_SCRIPT)
        chunks, offset, added_bytes = [], 0, 0
        for unit, span in zip(baseline.units,baseline.state,strict=True):
            value = targets.get(unit.key,unit.source)
            if value == unit.source:
                continue
            if mode=='choices':
                value = _choice_write(value,locale)
            added_bytes += len(value.encode('utf8')) - len(native.text[span.start:span.stop].encode('utf8'))
            chunks.extend((native.text[offset:span.start],value))
            offset = span.stop
        if not chunks:
            return baseline.raw
        if len(baseline.raw)+added_bytes>MAX_SCRIPT:
            raise FormatError('limit','Raging Loop auxiliary output exceeds native budget')
        chunks.append(native.text[offset:])
        output = encode(native,''.join(chunks),max_script=MAX_SCRIPT)
        fresh = self.parse(output,config)
        expected = [(unit.key, targets.get(unit.key,unit.source)) for unit in baseline.units]
        if [(unit.key,unit.source) for unit in fresh.units]!=expected:
            raise FormatError('literal','Display edit changed the verified Raging Loop auxiliary projection')
        return output

