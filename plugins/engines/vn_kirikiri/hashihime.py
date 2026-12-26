# SPDX-License-Identifier: GPL-3.0-only
"""Static visible spans of the localized Hashihime story scripts.

This reader is for already verified plain text. It never evaluates attributes,
opens referenced files, executes commands or derives names from voice paths.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import hashihime_labels, hashihime_ui


VARIANT = 'hashihime-plain-v1'
_CONFIG = {'variant': VARIANT, 'encoding': 'utf-16-le'}
LABELS = 'hashihime-labels-v1'
_CONFIG_LABELS = dict(_CONFIG, dialect=LABELS)
_ID = 'vn_kirikiri:kag'
_PAGE = '[np][er][hr]'
_MAX_BYTES = 4 * 1024**2
_MAX_LINE = 8192
_MAX_UNITS = 100000
_BAD = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029\ufeff]')
_LITERAL = re.compile(r'名前[ \t]+n[ \t]*=[ \t]*"([\w .?？’「」-]{1,96})"')
_VOICE = re.compile(r'ボイス\w{0,16}[ \t]+(?:fn|storage)="[\w .()-]{1,200}"')
_SIMPLE = frozenset(('i', '/i', 'r', 'l', '/term', 'endhact', 'mt', 'endlink'))
_FORBIDDEN = frozenset(('iscript', 'endscript', 'macro', 'endmacro', 'ignore', 'endignore'))
# Typographical bracket sequences in the Chinese texts. Keep their exact bytes
# out of the editable spans, without assigning control semantics to them.
_TYPO = ('[[l]r]', '[l]r]', '][r]', '[[r]')


@dataclass(frozen=True)
class _State:
    digest: str
    spans: tuple


def validate_config(config):
    _config(config)


def _config(config):
    if not isinstance(config, Mapping):
        raise FormatError('config', 'Expected the Hashihime UTF-16LE variant')
    if 'speakers' in config:
        from . import hashihime_names
        if (len(config) != 3 or set(config) != {'variant', 'encoding', 'speakers'}
                or any(type(k) is not str for k in config)
                or any(type(config[k]) is not str or config[k] != v for k, v in _CONFIG.items())):
            raise FormatError('config', 'Expected a pinned Hashihime nameplate variant')
        return hashihime_names.config(config)
    expected = _CONFIG_LABELS if 'dialect' in config else _CONFIG
    seen = set()
    for key in config:
        if type(key) is not str or key not in expected or key in seen:
            raise FormatError('config', 'Unsupported Hashihime setting')
        value = config[key]
        if type(value) is not str or value != expected[key]:
            raise FormatError('config', 'Unsupported Hashihime setting')
        seen.add(key)
    if len(seen) != len(expected):
        raise FormatError('config', 'Incomplete Hashihime configuration')
    return expected


def candidate(file_name, raw):
    if (type(file_name) is not str or type(raw) is not bytes
            or len(raw) > _MAX_BYTES or not raw.startswith(b'\xff\xfe')):
        return False
    if file_name in hashihime_labels.TJS:
        try:
            labels = hashihime_labels.match(raw[2:].decode('utf-16-le'))
        except UnicodeError:
            return False
        return labels is not None and labels[0] == file_name
    if file_name in hashihime_ui.TJS or file_name == hashihime_ui.SAVE:
        try:
            ui = hashihime_ui.match(raw[2:].decode('utf-16-le'))
        except UnicodeError:
            return False
        return ui is not None and ui[0] == file_name
    return file_name.casefold().endswith('.ks') and _PAGE.encode('utf-16-le') in raw


def _tag(line, start):
    """Quoted attributes can contain nested brackets, for example link targets."""
    quote = None
    i = start + 1
    while i < len(line):
        char = line[i]
        if quote:
            if char == '\\':
                i += 1
            elif char == quote:
                quote = None
        elif char in ('"', "'"):
            quote = char
        elif char == '[':
            raise FormatError('syntax', 'Unexpected nested KAG tag')
        elif char == ']':
            body = line[start + 1:i].strip(' \t')
            name = re.match(r'/?\w+(?=[ \t]|$)', body)
            if not name or name[0].lower() in _FORBIDDEN:
                raise FormatError('syntax', 'Unsupported KAG control block')
            return i + 1, name[0], body
        i += 1
    raise FormatError('syntax', 'Unterminated KAG tag')


def _speaker(body):
    match = _LITERAL.fullmatch(body)
    if match:
        name = match[1].strip()
        if name not in ('', '?', '？') and '_' not in name:
            return name
    return None


def parse(raw, config):
    settings = _config(config)
    if 'speakers' in settings:
        from . import hashihime_names
        return hashihime_names.parse(raw, settings)
    labels = settings is _CONFIG_LABELS
    if type(raw) is not bytes or len(raw) > _MAX_BYTES:
        raise FormatError('limit', 'Hashihime scenario exceeds the input budget')
    if not raw.startswith(b'\xff\xfe'):
        raise FormatError('encoding', 'Expected a UTF-16LE BOM')
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid Hashihime UTF-16LE text') from exc
    if _BAD.search(text):
        raise FormatError('syntax', 'Unsupported control character in Hashihime text')
    if _PAGE not in text and (ui := hashihime_ui.match(text) or (labels and hashihime_labels.match(text))):
        spans = tuple((start, end, False) for _, start, end in ui[1])
        fields = tuple(Unit(key=key, source=text[start:end], order=i)
                       for i, (key, start, end) in enumerate(ui[1]))
        return Document(_ID, raw, fields, _State(sha256(raw).hexdigest(), spans))
    units, spans = [], []
    speaker = None
    offset = pages = controls = 0
    lines = text.splitlines(keepends=True)
    for number, line in enumerate(lines, 1):
        if number > 100000 or len(line) > _MAX_LINE:
            raise FormatError('limit', 'Hashihime line budget exceeded')
        base, offset = offset, offset + len(line)
        line = line.rstrip('\r\n')
        stripped = line.lstrip(' \t')
        if not stripped or stripped.startswith((';', '*')):
            speaker = None
            continue
        if stripped.startswith('@'):
            raise FormatError('syntax', 'Unexpected command line in Hashihime story')
        if labels and speaker is None and not stripped.startswith('['):
            speaker = hashihime_labels.explicit(lines, number, _speaker)
        pos = slot = 0
        opaque = False
        first = len(units)
        while pos < len(line):
            if line[pos] in '[]':
                slot += 1
                controls += 1
                if controls > 250000:
                    raise FormatError('limit', 'Hashihime control budget exceeded')
                if line.startswith(_PAGE, pos):
                    speaker = None
                    pages += 1
                    pos += len(_PAGE)
                    continue
                typo = next((token for token in _TYPO if line.startswith(token, pos)), None)
                if typo:
                    pos += len(typo)
                    continue
                if line[pos] == ']':
                    raise FormatError('syntax', 'Unexpected closing KAG bracket')
                pos, name, body = _tag(line, pos)
                if name == '名前':
                    speaker = _speaker(body)
                elif name in ('名前なし', 'link', 'stopse'):
                    speaker = None
                elif body in _SIMPLE or name == 'term' or _VOICE.fullmatch(body):
                    pass
                else:
                    # Control-only lines can contain scene, audio or state commands.
                    # Never carry a name or expose text across those lines.
                    opaque, speaker = True, None
                continue
            start = pos
            while pos < len(line) and line[pos] not in '[]':
                pos += 1
            segment = line[start:pos]
            value = segment.strip(' \t')
            if not value or not value.strip():
                continue
            if len(units) >= _MAX_UNITS:
                raise FormatError('limit', 'Hashihime text span budget exceeded')
            begin = start + len(segment) - len(segment.lstrip(' \t'))
            key = f'line-{number}-span-{slot}'
            units.append(Unit(key=key, source=value, order=len(units), speaker=speaker))
            spans.append((base + begin, base + begin + len(value), slot == 0))
        if opaque and len(units) != first:
            raise FormatError('syntax', 'Unexpected text next to an opaque command')
        if opaque:
            speaker = None
    if not pages or not units:
        raise FormatError('syntax', 'Expected visible Hashihime story pages')
    return Document(_ID, raw, tuple(units), _State(sha256(raw).hexdigest(), tuple(spans)))


def _matches(doc, checked):
    return (type(doc.raw) is bytes and doc.raw == checked.raw and doc.format_id == _ID
            and type(doc.api_version) is int and doc.api_version == 1 and not doc.diagnostics
            and doc.units == checked.units and type(doc.state) is _State and doc.state == checked.state)


def render(doc, translations, config):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Hashihime requires an inspected document and mapping')
    config = _config(config)
    if 'speakers' in config:
        from . import hashihime_names
        return hashihime_names.render(doc, translations, config)
    checked = parse(doc.raw, config)
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Hashihime document changed')
    keys = {u.key for u in checked.units}
    edits = {}
    total = 0
    for key in translations:
        if type(key) is not str or key not in keys or key in edits:
            raise FormatError('unknown_key', 'Unknown Hashihime span')
        value = translations[key]
        if type(value) is not str or len(value) > _MAX_LINE:
            raise FormatError('text', 'Expected bounded Hashihime text')
        if key.startswith('ui-label-') and not hashihime_labels.valid(key, value):
            raise FormatError('text', 'Expected a literal menu label with its original accelerator format')
        if key.startswith('ui-') and not hashihime_ui.valid(key, value):
            raise FormatError('text', 'Expected a bounded Hashihime glossary or menu literal')
        total += len(value)
        if total > _MAX_BYTES // 2:
            raise FormatError('limit', 'Hashihime edits exceed output budget')
        edits[key] = value
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Hashihime document changed during rendering')
    text = checked.raw[2:].decode('utf-16-le')
    parts, desired = [], []
    prev = 0
    for unit, (start, end, initial) in zip(checked.units, checked.state.spans, strict=True):
        value = edits.get(unit.key, unit.source)
        if value != unit.source:
            if (_BAD.search(value) or any(c in value for c in '\r\n\t[]')
                    or value != value.strip(' \t') or (value and not value.strip())
                    or (initial and value.lstrip().startswith(('@', '*', ';')))):
                raise FormatError('text', 'Translation cannot introduce KAG syntax or a line break')
            parts.extend((text[prev:start], value))
            prev = end
        if value:
            desired.append((unit.key, value, unit.speaker))
    if not parts:
        return checked.raw
    parts.append(text[prev:])
    try:
        output = b'\xff\xfe' + ''.join(parts).encode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid UTF-16LE target') from exc
    fresh = parse(output, config)
    if [(u.key, u.source, u.speaker) for u in fresh.units] != desired:
        raise FormatError('structure', 'Translation changed Hashihime scenario layout')
    return output
