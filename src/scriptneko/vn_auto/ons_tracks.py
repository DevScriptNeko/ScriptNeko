# SPDX-License-Identifier: GPL-3.0-only
"""Separate parallel plain Ponscripter chapters before the caret codec runs.

The engine documents labels and literal spans, not language detection. This
layout has complete, paired voiced/unvoiced exits per chapter. Never evaluate
the condition, assume a speaker, or guess a locale from an author's name.
"""
import re
from collections import defaultdict
from collections.abc import Mapping

from scriptneko.game_assets.contracts import GameAssetError

_LABEL = re.compile(r'\*([A-Za-z_][A-Za-z_0-9]{0,127})[ \t]*(?:;.*)?')
_ENTRY = re.compile(r'[A-Za-z][A-Za-z0-9]*_mini_title[0-9]*')
_EXIT = re.compile(r'generated_([A-Za-z][A-Za-z0-9]*)_voiced_([A-Za-z0-9]+)')
_MARKER = re.compile(rb'(?mi)^[ \t]*\*(?:generated_\w+_(?:un)?voiced_jp|\w+_continue_jp)\b')
_COMMAND = re.compile(r'\^(?:~[^~]{0,512}~)*[ \t]*(?:dwave|mov|goto|gosub|lsp|bg)\b[ \t]+', re.I)
_MEASURE = re.compile(r'h_(?:centreline|textheight)\b', re.I)
_KANA = re.compile('[ぁ-ゖァ-ヺ]')
_ENGLISH = re.compile(r'\b(?:you|the|this|there|was|are|and|with|yes|no)\b', re.I | re.ASCII)
_EN_ASSET = re.compile(r'lsp[ \t]+\d+[ \t]*,[ \t]*"[^"\r\n]{0,64};english[\\/]sys[\\/]', re.I)


def marked(data):
    return bool(_MARKER.search(data))


def _exit(lines, labels, index):
    if index + 2 >= len(labels):
        return
    (first, name), (middle, alternate), (last, continuation) = labels[index:index + 3]
    match = _EXIT.fullmatch(name)
    if not match or last - first > 16:
        return
    chapter, track = match.groups()
    if (alternate != f'generated_{chapter}_unvoiced_{track}'
            or continuation != f'{chapter}_continue_{track}'):
        return
    guard = [line for line in lines[max(0, first - 4):first] if line]
    if guard[-2:] != [f'if %unvoiced_mode == 0 goto *{name}', f'goto *{alternate}']:
        return
    for block in (lines[first + 1:middle], lines[middle + 1:last]):
        if [line for line in block if line][-1:] != [f'goto *{continuation}']:
            return
    return chapter, track


def _intervals(lines, labels, begin, end, locale):
    # The standard codec edits whole label ranges. Exclude the entire range
    # for command-like text and derived layout copies it cannot synchronize.
    sections = []
    skipped = witnesses = 0
    has_english_assets = False
    opened = None
    for i in range(begin, end):
        start, label = labels[i]
        unsafe = False
        local_witnesses = 0
        for line in lines[start + 1:labels[i + 1][0]]:
            if _MEASURE.match(line) or _COMMAND.match(line):
                unsafe = True
            elif _EN_ASSET.match(line):
                has_english_assets = True
            elif line.startswith('^'):
                kana = bool(_KANA.search(line))
                if locale == 'ja':
                    if not kana and _ENGLISH.search(line):
                        unsafe = True
                    local_witnesses += kana
                else:
                    if kana:
                        return None
                    local_witnesses += bool(_ENGLISH.search(line))
        if unsafe:
            skipped += 1
            if opened is not None:
                sections.append((opened, label))
                opened = None
        else:
            witnesses += local_witnesses
            if opened is None:
                opened = label
    if opened is not None:
        sections.append((opened, labels[end][1]))
    if witnesses >= 2 and (locale == 'ja' or has_english_assets) and sections:
        return sections, skipped


def _tracks(data):
    if data.count(b'\n') + data.count(b'\r') > 400_000:
        return
    lines = [line.strip(' \t') for line in data.decode('utf-8-sig').splitlines()]
    labels = []
    seen = set()
    for number, line in enumerate(lines):
        if not line.startswith('*'):
            continue
        match = _LABEL.fullmatch(line)
        if not match or match[1].casefold() in seen or len(labels) >= 8192:
            return
        seen.add(match[1].casefold())
        labels.append((number, match[1]))
    begin = None
    tracks = defaultdict(list)
    skipped = defaultdict(int)
    chapter_ids = defaultdict(set)
    closed = set()
    for index, (_, label) in enumerate(labels):
        if _ENTRY.fullmatch(label):
            if begin is not None:
                return
            begin = index
        elif _EXIT.fullmatch(label):
            pair = _exit(lines, labels, index)
            if begin is None or not pair:
                return
            chapter, track = pair
            closed.update((index + 1, index + 2))
            locale = 'ja' if track == 'jp' else 'en'
            intervals = _intervals(lines, labels, begin, index, locale)
            if not intervals or (locale == 'ja' and chapter in chapter_ids[locale]):
                return
            chapter_ids[locale].add(chapter)
            tracks[locale].extend(intervals[0])
            skipped[locale] += intervals[1]
            begin = None
        elif (label.endswith(('_voiced_jp', '_unvoiced_jp', '_continue_jp'))
              or '_unvoiced_' in label or '_continue_' in label) and index not in closed:
            return
    if (begin is not None or not chapter_ids['ja'] or chapter_ids['ja'] != chapter_ids['en']
            or any(len(spans) > 16 for spans in tracks.values())):
        return
    # One explicit ending per source must survive exclusions so the saved plan
    # can recover the same locale without introducing extra codec parameters.
    if any(_locale(spans) != locale for locale, spans in tracks.items()):
        return
    return tracks, skipped


def select(data, source_locale, result):
    found = _tracks(data)
    if not found:
        if result is not None:
            result.issues['ambiguous'] += 1
        return
    tracks, skipped = found
    if result is not None:
        result.languages.update(tracks)
    if source_locale not in tracks:
        if result is not None and source_locale:
            result.issues['language_variant'] += 1
        return
    if result is not None:
        result.issues['unsupported'] += skipped[source_locale]
    return [{'start_label': start, 'end_label': end} for start, end in tracks[source_locale]]


def _locale(spans):
    languages = {'ja' if match[2] == 'jp' else 'en'
                 for _, end in spans if end and (match := _EXIT.fullmatch(end))}
    return next(iter(languages)) if len(languages) == 1 else None


def source_locales(sources):
    languages = set()
    for source in sources:
        for rule in source.rules:
            if rule.kind != 'dialogue':
                continue
            config = rule.codec.config
            if rule.codec.codec_id != 'vn_ponscripter:plain-caret-literals':
                languages.add(config.get('source_language'))
                continue
            sections = config.get('sections', [])
            if (not isinstance(sections, (tuple, list)) or not 1 <= len(sections) <= 16
                    or any(not isinstance(row, Mapping) or not isinstance(row.get('start_label'), str)
                           for row in sections)):
                raise GameAssetError('lineage', 'Expected bounded Ponscripter language sections')
            if (len(sections) == 1 and sections[0]['start_label'].casefold() == 'start'
                    and sections[0].get('end_label') is None):
                languages.add(None)
                continue
            if any(not isinstance(row.get('end_label'), str) for row in sections):
                raise GameAssetError('lineage', 'Expected explicit language interval boundaries')
            locale = _locale((row.get('start_label'), row.get('end_label')) for row in sections)
            if not locale:
                raise GameAssetError('lineage', 'Expected bounded Ponscripter language sections')
            languages.add(locale)
    if len(languages) > 1:
        raise GameAssetError('lineage', 'Ponscripter languages must not be mixed')
    return tuple(languages) if languages and None not in languages else None
