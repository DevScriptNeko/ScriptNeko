# SPDX-License-Identifier: GPL-3.0-only
"""Visible bracket labels in the verified Manatsu no Kagerou KAG layout.

The base KAG parser owns syntax and byte-preserving writes. Its visible spans
let us exclude labels inside code and bind only physical, adjacent speakers.
"""
from collections.abc import Mapping
from codecs import BOM_UTF16_LE
from dataclasses import dataclass, replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError


VARIANT = 'kag-bracket-label-v1'
SOURCE_SHA256 = 'c69672f8b9291ce8a111275c8ce1262778601c63c64efcc0c297e16ff1a5c707'
_LAYOUT_SHA256 = 'd71521ecea25e252e131b7c68893ad76d5ef37fb9b05e775c2b9da846856f33f'
_UTF16_LAYOUT_SHA256 = '271be89fb2c9dd7d63ae8eaa4d5f8c374da7d82a7b1ce4b749d35aae6ec14466'
_MAX_BYTES = 4 * 1024**2
_LABEL = re.compile(r'【([^【】\r\n]{1,32})】')
_BREAK = '[r]\r\n'
# In this exact layout one immediate span is not a quote in the original.
# Never infer a new link from punctuation supplied by a translator.
_UNQUOTED = 'line-694-span-0'


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    layout: str
    encoding: str


def config(encoding='cp932'):
    if type(encoding) is not str or encoding not in ('cp932', 'utf-16-le'):
        raise FormatError('config', 'Choose CP932 or UTF-16 LE with BOM for bracket labels')
    return {'variant': VARIANT, 'encoding': encoding}


def _capture(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected KAG label settings')
    captured = {}
    for key in settings:
        if type(key) is not str or key not in ('variant', 'encoding') or key in captured:
            raise FormatError('config', 'Unknown or duplicate KAG label setting')
        value = settings[key]
        if type(value) is not str:
            raise FormatError('config', 'Expected string KAG label settings')
        captured[key] = value
    if captured != config(captured.get('encoding')):
        raise FormatError('config', 'Incomplete KAG label settings')
    return captured['encoding']


def validate_config(settings):
    _capture(settings)


def _structure(base):
    """Fingerprint commands and label bytes independently of editable text."""
    text, raw = base.state.text, base.raw
    checksum = sha256()
    previous, byte_position = 0, len(base.state.bom)
    encoding = base.state.encoding
    labels = {}
    for unit, (_, left, right, _) in zip(base.units, base.state.spans, strict=True):
        gap = len(text[previous:left].encode(encoding))
        length = len(text[left:right].encode(encoding))
        begin = byte_position + gap
        checksum.update(gap.to_bytes(4, 'little'))
        checksum.update(raw[byte_position:begin])
        checksum.update(unit.key.encode('ascii') + b'\0')
        at_start = not left or text[left - 1] == '\n'
        match = _LABEL.fullmatch(text, left, right) if at_start and text.startswith(_BREAK, right) else None
        if match:
            labels[unit.key] = match[1]
            checksum.update(length.to_bytes(4, 'little'))
            checksum.update(raw[begin:begin + length])
        else:
            checksum.update(b'\0\0\0\0')
        byte_position, previous = begin + length, right
    checksum.update(raw[byte_position:])
    return checksum.hexdigest(), labels


def _parse(raw, encoding):
    from .scenario import KagScenario

    if type(raw) is not bytes or len(raw) > _MAX_BYTES:
        raise FormatError('limit', 'Expected a bounded KAG scenario')
    utf16 = encoding == 'utf-16-le'
    if raw.startswith(BOM_UTF16_LE) != utf16:
        raise FormatError('encoding', 'UTF-16 LE requires its BOM')
    base = KagScenario().parse(raw, {'variant': 'kag-text-v1', 'encoding': encoding})
    layout, labels = _structure(base)
    if layout != (_UTF16_LAYOUT_SHA256 if utf16 else _LAYOUT_SHA256) or not labels:
        raise FormatError('structure', 'Unrecognized KAG label layout')

    units = []
    spans = base.state.spans
    for i, unit in enumerate(base.units):
        if unit.key in labels:
            continue
        speaker = None
        if i:
            key, _, end, _ = spans[i - 1]
            name = labels.get(key)
            if (name and name.isalnum() and key != _UNQUOTED
                    and end + len(_BREAK) == spans[i][1]):
                speaker = name
        units.append(replace(unit, order=len(units), speaker=speaker))
    state = _Snapshot(base.state.digest, layout, encoding)
    return base, Document(base.format_id, raw, tuple(units), state)


def candidate(raw):
    """Accept the original and same-layout translations, never a lookalike."""
    if type(raw) is not bytes or not 0 < len(raw) <= _MAX_BYTES:
        return False
    if sha256(raw).hexdigest() == SOURCE_SHA256:
        return True
    encoding = 'utf-16-le' if raw.startswith(BOM_UTF16_LE) else 'cp932'
    if '【'.encode(encoding) not in raw or '】[r]\r\n'.encode(encoding) not in raw:
        return False
    try:
        _parse(raw, encoding)
    except FormatError:
        return False
    return True


def parse(raw, config):
    return _parse(raw, _capture(config))[1]


def _matches(doc, checked):
    return (type(doc.raw) is bytes and type(doc.api_version) is int and doc == checked
            and type(doc.state) is _Snapshot and doc.state == checked.state)


def render(doc, translations, config):
    from .scenario import KagScenario

    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected the inspected KAG label document')
    raw = doc.raw
    encoding = _capture(config)
    base, checked = _parse(raw, encoding)
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'KAG text or labels changed after import')
    values = KagScenario._capture_targets(translations, {u.key: u.source for u in checked.units})
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'KAG snapshot changed while reading translations')
    if sum(map(len, values.values())) > _MAX_BYTES:
        raise FormatError('limit', 'KAG label translation exceeds the text budget')
    if any(not value for value in values.values()):
        raise FormatError('structure', 'An empty target would remove the original text position')
    output = KagScenario().render(base, values, {'variant': 'kag-text-v1', 'encoding': encoding})
    if output != raw:
        _, fresh = _parse(output, encoding)
        expected = tuple(replace(u, source=values.get(u.key, u.source)) for u in checked.units)
        if fresh.units != expected:
            raise FormatError('structure', 'Translation changed KAG text positions or labels')
    return output
