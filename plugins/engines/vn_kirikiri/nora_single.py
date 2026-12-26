# SPDX-License-Identifier: GPL-3.0-only
"""Explicit import of the single-track Nora PSB. This document declares no locale."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit
from . import nora, psb_plain


VARIANT = 'nora-single-plain-v1'
_STOCK = 'a88c3cc02aa7e1fb1121cd6ad6655518c6d7689baf1abce1b0f5a4868f8ddca6'
_PAUSE = '%w$wcwait;'
_COLUMNS = ((6, 6, 6, 6), (6, 9, 6, 9) + (6,) * 10)


def config():
    return {'variant': VARIANT}


def validate_config(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Select the single-track Nora document explicitly')
    keys = iter(settings)
    key = next(keys, None)
    if type(key) is not str or key != 'variant' or any(True for _ in keys):
        raise FormatError('config', 'No additional options are supported for this document')
    value = settings[key]
    if type(value) is not str or value != VARIANT:
        raise FormatError('config', 'Expected the single-track Nora variant')


def is_stock(raw):
    """For explicit selection from the checked XP3 base. Never infer a language."""
    return type(raw) is bytes and sha256(raw).hexdigest() == _STOCK


def _check(valid):
    if not valid:
        raise FormatError('syntax', 'Expected the reviewed single-track Nora scene layout')


def _speaker(row):
    speaker = row[0]
    voices = row[3]
    if speaker is None:
        _check(voices is None)
        return None
    _check(nora._string(speaker) and len(speaker) <= 160 and nora._safe(speaker)
           and speaker.strip(' \u3000-?？') and type(voices) is list and len(voices) == 1
           and type(voices[0]) is dict and nora._string(voices[0].get('name'))
           and voices[0]['name'] == speaker)
    return str(speaker)


@dataclass(frozen=True)
class _State:
    digest: str
    groups: tuple


def parse(raw, config):
    validate_config(config)
    root = psb_plain.parse(raw).root
    _check(type(root) is dict and set(root) == {'hash', 'name', 'outlines', 'scenes'}
           and nora._string(root['hash']) and nora._string(root['name'])
           and type(root['outlines']) is list and type(root['scenes']) is list
           and len(root['scenes']) == len(_COLUMNS))
    units, groups = [], []
    for sn, (scene, layout) in enumerate(zip(root['scenes'], _COLUMNS, strict=True)):
        _check(type(scene) is dict and type(scene.get('lines')) is list
               and 'selects' not in scene and type(scene.get('texts')) is list
               and len(scene['texts']) == len(layout))
        for rn, (row, columns) in enumerate(zip(scene['texts'], layout, strict=True)):
            _check(type(row) is list and len(row) == columns and row[1] is None
                   and nora._string(row[2]) and len(row[2]) <= nora._MAX_TEXT
                   and type(row[4]) is int and type(row[5]) is dict)
            speaker = _speaker(row)
            path = ('scenes', sn, 'texts', rn)
            parts = str(row[2]).split(_PAUSE)
            _check(len(parts) == (3 if columns == 9 else 1) and all(nora._safe(s) for s in parts))
            if columns == 9:
                _check(row[6] is None and all(nora._string(v) and v == ''.join(parts) for v in row[7:]))
            first = len(units)
            for i, part in enumerate(parts):
                key = f'single-scene-{sn}-texts-{rn}-part-{i}'
                units.append(Unit(key=key, source=part, speaker=speaker, order=len(units)))
            groups.append((path, first, len(units)))
    state = _State(sha256(raw).hexdigest(), tuple(groups))
    return Document(nora._FORMAT, raw, tuple(units), state)


def _same(doc, checked):
    return (type(doc.raw) is bytes and doc.raw == checked.raw and doc.format_id == checked.format_id
            and type(doc.api_version) is int and doc.api_version == 1 and not doc.diagnostics
            and doc.units == checked.units and type(doc.state) is _State and doc.state == checked.state)


def render(doc, translations, config):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected a single-track Nora document')
    checked = parse(doc.raw, config)
    if not _same(doc, checked):
        raise FormatError('snapshot', 'The inspected single-track document changed')
    keys = {u.key for u in checked.units}
    edits = {}
    for key in translations:
        if type(key) is not str or len(key) > 96 or key not in keys or key in edits:
            raise FormatError('unknown_key', 'Unknown or duplicate single-track Nora segment')
        value = translations[key]
        if type(value) is not str or not nora._safe(value):
            raise FormatError('text', 'Expected nonempty plain text without commands')
        edits[key] = value
    if not _same(doc, checked):
        raise FormatError('snapshot', 'The document changed while reading translations')
    changes = {}
    for path, first, end in checked.state.groups:
        units = checked.units[first:end]
        parts = [edits.get(u.key, u.source) for u in units]
        if parts == [u.source for u in units]:
            continue
        text = _PAUSE.join(parts)
        if len(text) > nora._MAX_TEXT:
            raise FormatError('limit', 'Edited Nora cell exceeds text budget')
        changes[(*path, 2)] = text
        if len(parts) == 3:
            changes[(*path, 7)] = changes[(*path, 8)] = ''.join(parts)
    if not changes:
        return checked.raw
    output = psb_plain.rewrite_paths(checked.raw, changes)
    fresh = parse(output, config)
    if fresh.state.groups != checked.state.groups or any(
            old.key != new.key or old.speaker != new.speaker or edits.get(old.key, old.source) != new.source
            for old, new in zip(checked.units, fresh.units, strict=True)):
        raise FormatError('structure', 'Nora single-track speaker or layout changed')
    return output


def verify_edit(before, after):
    """Replay the only permitted mutations on the exact stock XP3 member."""
    if not is_stock(before):
        raise FormatError('snapshot', 'Expected the reviewed single-track Nora member')
    settings = config()
    original, edited = parse(before, settings), parse(after, settings)
    requested = {u.key: u.source for u in edited.units}
    if render(original, requested, settings) != after:
        raise FormatError('structure', 'Unrelated changes in single-track Nora member')
