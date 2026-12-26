# SPDX-License-Identifier: GPL-3.0-only
"""Localized text cells in the verified, resource-free Marco SCN layout."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from . import psb_plain


VARIANT = 'marco-plain-v1'
_FORMAT = 'vn_kirikiri:kag'
_LOCALES = ('ja', 'en', 'zh-CN', 'zh-TW', 'fr')
_FORBIDDEN = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff\[\]<>\\@%$&#{}]')
_MAX_TEXT = 16384
_MAX_UNITS = 100000


def config(locale):
    if type(locale) is not str or locale not in _LOCALES:
        raise FormatError('config', 'Choose one of the source languages of the Marco scenario')
    return {'variant': VARIANT, 'locale': locale}


def validate_config(settings):
    _capture(settings)


def _capture(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected a Marco language selection')
    options = {}
    for key in settings:
        if type(key) is not str or key not in ('variant', 'locale') or key in options:
            raise FormatError('config', 'Unexpected Marco option')
        options[key] = settings[key]
    if type(options.get('variant')) is not str or options['variant'] != VARIANT:
        raise FormatError('config', 'Invalid Marco variant')
    return config(options.get('locale'))


def _check(valid):
    if not valid:
        raise FormatError('syntax', 'Expected native Marco scene and language arrays')


def _string(value):
    return type(value) is psb_plain.String


def _speaker(row, cell):
    # Localized display name only. The voice or an internal identifier cannot
    # supply a missing name. Do not assign chorus or conflicting voice rows.
    text = cell[0]
    voices = row[3]
    if (not text or not row[0] or len(text) > 160 or _FORBIDDEN.search(text)
            or not text.strip(' \u3000-?？') or (voices and (len(voices) != 1
            or voices[0].get('name') != row[0]))):
        return None
    return str(text).strip() or None


def _cells(root):
    _check(set(root) == {'hash', 'name', 'outlines', 'scenes'}
           and _string(root['hash']) and _string(root['name']) and root['name']
           and type(root['outlines']) is list and type(root['scenes']) is list)
    for scene_number, scene in enumerate(root['scenes']):
        _check(type(scene) is dict and type(scene.get('lines')) is list
               and type(scene.get('texts', [])) is list and type(scene.get('selects', [])) is list)
        for row_number, row in enumerate(scene.get('texts', ())):
            _check(type(row) is list and len(row) == 6 and type(row[2]) is list
                   and len(row[2]) in (4, 5) and type(row[4]) is int and type(row[5]) is dict
                   and all(x is None or _string(x) for x in row[:2])
                   and (row[3] is None or (type(row[3]) is list and all(
                       type(voice) is dict and _string(voice.get('name')) for voice in row[3]))))
            for lang, cell in enumerate(row[2]):
                _check(type(cell) is list and len(cell) in ((2, 4) if lang == 0 else (3, 4))
                       and (cell[0] is None or _string(cell[0])) and _string(cell[1])
                       and all(_string(s) for s in cell[2:]))
                path = ('scenes', scene_number, 'texts', row_number, 2, lang, 1)
                yield lang, path, cell[1], _speaker(row, cell)
        for choice_number, choice in enumerate(scene.get('selects', ())):
            _check(type(choice) is dict and _string(choice.get('target')) and _string(choice.get('storage'))
                   and _string(choice.get('text')) and type(choice.get('language')) is list
                   and len(choice['language']) in (4, 5) and choice['language'][0] is None)
            base = ('scenes', scene_number, 'selects', choice_number)
            yield 0, (*base, 'text'), choice['text'], None
            for lang, branch in enumerate(choice['language'][1:], 1):
                _check(type(branch) is dict and _string(branch.get('text')))
                yield lang, (*base, 'language', lang, 'text'), branch['text'], None


def _safe(text):
    return 0 < len(text) <= _MAX_TEXT and bool(text.strip()) and not _FORBIDDEN.search(text)


def _literal_percent(text):
    return (len(text) < _MAX_TEXT and text.count('%') == 1
            and _safe(text.replace('%', '')))


_RUBY = re.compile(r'\[(\u3000{3}[\u30A1-\u30FA\u30FC]{1,2})\]([\u4E00-\u9FFF])')


@dataclass(frozen=True)
class _Ruby:
    prefixes: tuple[str, str, str]


def _tail(text):
    return (_safe(text) and '「' not in text and '」' not in text)


def _ruby_tail(cell):
    # This edition has a single run of four annotated ideographs. Expose
    # only the shared plain suffix inside the quotes. Never edit a reading.
    raw, spoken, visible = cell[1:]
    if not raw.startswith('「') or not raw.endswith('」') or len(raw) > _MAX_TEXT:
        return None
    offset = 1
    reading = display = '「'
    for _ in range(4):
        annotation = _RUBY.match(raw, offset)
        if not annotation:
            return None
        reading += annotation[1]
        display += annotation[2]
        offset = annotation.end()
    suffix = raw[offset:-1]
    if (not _tail(suffix) or spoken != reading + suffix + '」'
            or visible != display + suffix + '」'):
        return None
    return suffix, _Ruby((raw[:offset], reading, display))


def _editable(root):
    for lang, path, text, speaker in _cells(root):
        if path[2] == 'texts':
            cell = root['scenes'][path[1]]['texts'][path[3]][2][lang]
            if len(cell) == 4:
                # An exact, redundant display string certifies one escaped
                # literal. Preserve both fields together or neither of them.
                if (lang and not cell[2] and _literal_percent(cell[3])
                        and text == cell[3].replace('%', '\\%')):
                    yield lang, path, cell[3], speaker, True
                elif not lang and (ruby := _ruby_tail(cell)):
                    yield lang, path, ruby[0], speaker, ruby[1]
                continue
            if len(cell) > 2 and cell[2]:
                continue
        if _safe(text):
            yield lang, path, text, speaker, False


def languages(raw):
    available = {lang for lang, *_ in _editable(psb_plain.parse(raw).root)}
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
    paths: tuple
    percents: tuple
    ruby: tuple


def _parse(raw, locale):
    lang = _LOCALES.index(locale)
    units, paths, percents, ruby = [], [], [], []
    budget = 0
    for index, path, text, speaker, escaped in _editable(psb_plain.parse(raw).root):
        if lang != index:
            continue
        budget += len(text)
        if len(units) >= _MAX_UNITS or budget > 8 * 1024**2:
            raise FormatError('limit', 'Marco text budget exceeded')
        key = f'{locale}-scene-{path[1]}-{path[2]}-{path[3]}'
        annotation = escaped if isinstance(escaped, _Ruby) else None
        if annotation:
            key += '-ruby-tail'
        units.append(Unit(key=key, source=str(text), order=len(units), speaker=speaker))
        paths.append(path)
        percents.append(escaped is True)
        ruby.append(annotation)
    if not units:
        raise FormatError('empty', 'No supported Marco text in the selected language')
    state = _State(sha256(raw).hexdigest(), locale, tuple(paths), tuple(percents), tuple(ruby))
    return Document(_FORMAT, raw, tuple(units), state)


def parse(raw, config):
    return _parse(raw, _capture(config)['locale'])


def _matches(doc, checked):
    return (type(doc.raw) is bytes and doc.raw == checked.raw and doc.format_id == _FORMAT
            and type(doc.api_version) is int and doc.api_version == 1 and not doc.diagnostics
            and doc.units == checked.units and type(doc.state) is _State and doc.state == checked.state)


def render(doc, translations, config):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected the inspected Marco document')
    checked = parse(doc.raw, config)
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Source scenario or selected language changed')
    keys = {unit.key: unit for unit in checked.units}
    edits, changes = {}, {}
    total = 0
    for key in translations:
        if type(key) is not str or len(key) > 96 or key not in keys or key in edits:
            raise FormatError('unknown_key', 'Unknown or duplicate Marco text cell')
        value = translations[key]
        if type(value) is not str or len(value) > _MAX_TEXT:
            raise FormatError('text', 'Expected a bounded text replacement')
        total += len(value)
        if total > 8 * 1024**2:
            raise FormatError('limit', 'Marco edits exceed the scenario budget')
        if value != keys[key].source:
            order = keys[key].order
            path = checked.state.paths[order]
            if annotation := checked.state.ruby[order]:
                if not _tail(value) or len(annotation.prefixes[0]) + len(value) + 1 > _MAX_TEXT:
                    raise FormatError('text', 'Expected the plain suffix without quotes or annotations')
                for field, prefix in enumerate(annotation.prefixes, 1):
                    changes[(*path[:-1], field)] = prefix + value + '」'
            elif checked.state.percents[order]:
                if not _literal_percent(value):
                    raise FormatError('text', 'Keep exactly one literal percent sign in this line')
                changes[path] = value.replace('%', '\\%')
                changes[(*path[:-1], 3)] = value
            else:
                if not _safe(value):
                    raise FormatError('text', 'An edit must keep a nonempty plain text cell')
                changes[path] = value
        edits[key] = value
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'Scenario changed while reading translations')
    if not changes:
        return checked.raw
    output = psb_plain.rewrite_paths(checked.raw, changes)
    fresh = _parse(output, checked.state.locale)
    if (fresh.state.paths != checked.state.paths or fresh.state.ruby != checked.state.ruby
            or fresh.state.percents != checked.state.percents or any(
            old.key != new.key or old.speaker != new.speaker or edits.get(old.key, old.source) != new.source
            for old, new in zip(checked.units, fresh.units, strict=True))):
        raise FormatError('structure', 'Translation changed scenario layout or speakers')
    return output
