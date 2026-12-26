# SPDX-License-Identifier: GPL-3.0-only
"""Static, multilingual Nora SCN text, restricted to clear resource-free PSB v3."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from . import psb_plain


VARIANT = 'nora-plain-v1'
_FORMAT = 'vn_kirikiri:kag'
_LOCALES = ('ja', 'en', 'zh-CN', 'zh-TW')
_MAX_TEXT = 16384
_MAX_UNITS = 100000
_BUDGET = 8 * 1024**2
_FORBIDDEN = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff\[\]<>\\@%$&#{}]')
_CONTROL = re.compile(r'(%w\$wcwait;|\\[n%#&])')
_JA_CONTROL = re.compile(
    r'(%w\$wcwait;|\\[n%#]|\[(?:[ぁ-ゖァ-ヶ]{1,2}|・)\][ぁ-ゖ一-鿿])')
_CHOICE_MARK = re.compile(r'(\[、\][一-鿿])')
_AUX = {'%w$wcwait;': '', r'\n': '', r'\%': '%', r'\#': '#', r'\&': r'${$38}'}
_JAPANESE = re.compile(r'[\u3040-\u30ff\u4e00-\u9fff]')


def config(locale):
    if type(locale) is not str or locale not in _LOCALES:
        raise FormatError('config', 'Select a supported Nora source language')
    return {'variant': VARIANT, 'locale': locale}


def _capture(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected a Nora language selection')
    options = {}
    for key in settings:
        if type(key) is not str or key not in ('variant', 'locale') or key in options:
            raise FormatError('config', 'Unexpected Nora option')
        options[key] = settings[key]
    if type(options.get('variant')) is not str or options['variant'] != VARIANT:
        raise FormatError('config', 'Invalid Nora variant')
    return config(options.get('locale'))['locale']


def validate_config(settings):
    _capture(settings)


def _check(ok):
    if not ok:
        raise FormatError('syntax', 'Expected the reviewed Nora language and scene structure')


def _string(value):
    return type(value) is psb_plain.String


def _safe(text):
    return 0 < len(text) <= _MAX_TEXT and bool(text.strip()) and not _FORBIDDEN.search(text)


def _speaker(row, cell, lang):
    ident, voices = row[0], row[3]
    if not ident or (voices and (len(voices) != 1 or voices[0]['name'] != ident)):
        return None
    # In JA the row explicitly carries the primary identifier. A localized
    # alias overrides it. Never fill another locale from the Japanese ID.
    name = cell[0]
    if lang == 0 and name is None and _JAPANESE.search(ident):
        name = ident
    if not name or len(name) > 160 or not _safe(name) or not name.strip(' \u3000-?？'):
        return None
    return str(name).strip()


def _cells(root):
    _check(set(root) == {'hash', 'name', 'outlines', 'scenes', 'llmap'}
           and _string(root['hash']) and _string(root['name']) and root['name']
           and all(type(root[k]) is list for k in ('outlines', 'scenes', 'llmap')))
    total = 0
    for scene_index, scene in enumerate(root['scenes']):
        _check(type(scene) is dict and type(scene.get('lines')) is list
               and type(scene.get('texts', [])) is list and type(scene.get('selects', [])) is list)
        for n, row in enumerate(scene.get('texts', ())):
            _check(type(row) is list and len(row) == 6 and type(row[2]) is list and len(row[2]) == 4
                   and type(row[4]) is int and type(row[5]) is dict
                   and all(x is None or _string(x) for x in row[:2])
                   and (row[3] is None or (type(row[3]) is list and all(
                       type(v) is dict and _string(v.get('name')) for v in row[3]))))
            for lang, cell in enumerate(row[2]):
                _check(type(cell) is list and len(cell) in (2, 4)
                       and (cell[0] is None or _string(cell[0])) and all(_string(s) for s in cell[1:]))
                total += sum(len(s) for s in cell[1:])
                _check(total <= 4 * _BUDGET)
                base = ('scenes', scene_index, 'texts', n, 2, lang)
                yield lang, (*base, 1), cell[1], _speaker(row, cell, lang), (
                    tuple(((*base, j), cell[j]) for j in (2, 3)) if len(cell) == 4 else ())
        for n, choice in enumerate(scene.get('selects', ())):
            _check(type(choice) is dict and _string(choice.get('target')) and _string(choice.get('storage'))
                   and _string(choice.get('text')) and type(choice.get('language')) is list
                   and len(choice['language']) == 4 and choice['language'][0] is None)
            base = ('scenes', scene_index, 'selects', n)
            yield 0, (*base, 'text'), choice['text'], None, ()
            for lang, branch in enumerate(choice['language'][1:], 1):
                _check(type(branch) is dict and all(_string(branch.get(key))
                                                    for key in ('text', 'speechtext', 'searchtext')))
                prefix = (*base, 'language', lang)
                aux = tuple(((*prefix, k), branch[k]) for k in ('speechtext', 'searchtext'))
                yield lang, (*prefix, 'text'), branch['text'], None, aux


def _derived(parts, field=0):
    # One immutable cluster includes the annotation and the following glyph.
    # Speech uses the reading, search uses the glyph. Emphasis has no reading.
    def control(token):
        if token.startswith('['):
            return token[-1] if field or token[1:-2] == '・' else token[1:-2]
        return _AUX[token]
    return ''.join(control(s) if i % 2 else s for i, s in enumerate(parts))


def _parts(text, aux, lang=None, field=None):
    if not 0 < len(text) <= _MAX_TEXT or not text.strip():
        return ()
    if not aux:
        if _safe(text):
            return (str(text),)
        if lang in (2, 3) and field == 'texts' and text.count('\x08') == 1:
            parts = text.partition('\x08')
        elif lang == 0 and field == 'selects':
            parts = tuple(_CHOICE_MARK.split(str(text)))
        else:
            return ()
        # No projection to cross-check. Only the single observed separator
        # with plain, nonempty material on both sides is accepted.
        return parts if len(parts) == 3 and all(_safe(s) for s in parts[::2]) else ()
    if r'\&' in text and (lang != 1 or field != 'texts'):
        return ()
    pattern = _JA_CONTROL if lang == 0 and field == 'texts' else _CONTROL
    parts = tuple(pattern.split(str(text)))
    if len(parts) > 257 or any(_FORBIDDEN.search(s) for s in parts[::2]):
        return ()
    plain = _derived(parts)
    search = _derived(parts, 1) if '[' in text else plain
    if len(aux) != 2 or aux[0][1] != plain or aux[1][1] != search:
        return ()
    return parts


def languages(raw):
    available = {i for i, path, text, _, aux in _cells(psb_plain.parse(raw).root)
                 if any(t.strip() for t in _parts(text, aux, i, path[2])[::2])}
    return tuple(locale for index, locale in enumerate(_LOCALES) if index in available)


def candidate(name, raw):
    if type(name) is not str or not name.casefold().endswith('.scn'):
        return False
    try:
        return bool(languages(raw))
    except FormatError:
        return False


@dataclass(frozen=True)
class _State:
    digest: str
    locale: str
    groups: tuple


def _project(raw, root, locale):
    lang = _LOCALES.index(locale)
    units, groups = [], []
    budget = 0
    for i, path, text, speaker, aux in _cells(root):
        if i != lang:
            continue
        parts = _parts(text, aux, i, path[2])
        refs = []
        for j in range(0, len(parts), 2):
            s = parts[j]
            if not s.strip():
                continue
            budget += len(s)
            if len(units) >= _MAX_UNITS or budget > _BUDGET:
                raise FormatError('limit', 'Nora text exceeds the document budget')
            key = f'{locale}-scene-{path[1]}-{path[2]}-{path[3]}-part-{j // 2}'
            units.append(Unit(key=key, source=s, order=len(units), speaker=speaker))
            refs.append((key, j))
        if refs:
            groups.append((path, parts, tuple(k for k, _ in aux), tuple(refs)))
    if not units:
        raise FormatError('empty', 'No supported Nora text in this language')
    state = _State(sha256(raw).hexdigest(), locale, tuple(groups))
    return Document(_FORMAT, raw, tuple(units), state)


def parse(raw, config):
    locale = _capture(config)
    return _project(raw, psb_plain.parse(raw).root, locale)


def _matches(doc, checked):
    return (type(doc.raw) is bytes and doc.raw == checked.raw and doc.format_id == _FORMAT
            and type(doc.api_version) is int and doc.api_version == 1 and not doc.diagnostics
            and doc.units == checked.units and type(doc.state) is _State and doc.state == checked.state)


def render(doc, translations, config):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected an inspected Nora document')
    checked = parse(doc.raw, config)
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Nora document or language changed')
    keys = {unit.key: unit for unit in checked.units}
    edits, changes = {}, {}
    total = 0
    for key in translations:
        if type(key) is not str or len(key) > 96 or key not in keys or key in edits:
            raise FormatError('unknown_key', 'Unknown or duplicate Nora segment')
        value = translations[key]
        if type(value) is not str or not _safe(value):
            raise FormatError('text', 'Expected a nonempty plain text segment')
        total += len(value)
        if total > _BUDGET:
            raise FormatError('limit', 'Nora edits exceed the document budget')
        edits[key] = value
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Nora document changed while reading translations')
    for path, parts, aux, refs in checked.state.groups:
        updated = list(parts)
        for key, i in refs:
            if key in edits:
                updated[i] = edits[key]
        if tuple(updated) == parts:
            continue
        raw = ''.join(updated)
        if len(raw) > _MAX_TEXT:
            raise FormatError('limit', 'Edited Nora cell exceeds text budget')
        changes[path] = raw
        for field, key in enumerate(aux):
            changes[key] = _derived(updated, field)
    if not changes:
        return checked.raw
    output = psb_plain.rewrite_paths(checked.raw, changes)
    fresh = parse(output, config)
    if len(fresh.units) != len(checked.units) or any(
            old.key != new.key or old.speaker != new.speaker or edits.get(old.key, old.source) != new.source
            for old, new in zip(checked.units, fresh.units, strict=True)):
        raise FormatError('structure', 'Translation changed scenario layout or speakers')
    return output
