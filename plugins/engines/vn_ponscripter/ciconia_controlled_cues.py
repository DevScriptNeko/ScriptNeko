# SPDX-License-Identifier: GPL-3.0-only
"""Derive extra Ciconia speakers from exact bilingual quotation boundaries."""

from collections import defaultdict
from dataclasses import replace
from hashlib import sha256
import re

from .ciconia_authored_speaker import (
    CiconiaAuthoredSpeaker, CLOSING_CFG, COLOR_EN, COLOR_JP, UNIT_KEY, image, require,
)


CONFIG = {'variant': 'ciconia-wh-en-xor84-paired-controlled-continuations-v6'}
QUOTE_PAIRS = {'「': '」', '『': '』'}
QUOTES = frozenset('「」『』')
STANDALONE_JP = re.compile(r'langjp(?P<quote>.+?)(?:#FFFFFF)?(?P<end>[/\\])')
STANDALONE_EN = re.compile(r'langen(?:\^[^\^\r\n]*\^@)*\^[^\^\r\n]*\^(?:#FFFFFF)?(?P<end>[/\\])')
JP_FRAGMENT = re.compile(r'langjp(?P<text>[^\r\n]+?)(?:#FFFFFF)?(?P<end>[/\\])')
EN_FRAGMENT = re.compile(r'langen(?:\^[^\^"\r\n]*\^@)*\^[^\^"\r\n]*"?(?:[ \t]*)\^(?:#FFFFFF)?(?P<end>[/\\])')
THOUGHT_JP = re.compile(r'langjp（[^（）]+）(?:#FFFFFF)?[\\/]?')
SAFE_COMMANDS = re.compile(
    r'(?:wait|delay|textspeed|print) [0-9]+'
    r'|textspeeddefault'
    r'|(?:quake|quakex|quakey) [0-9]+,[0-9]+'
)
PINNED_EFFECTS = re.compile(r'se[123] [0-9]+|mcl [lcra],[0-9]+|csp (?:[0-9]+|msp_[a-z_]+)')
EFFECT_BLOCKS = {
    'mcl': 'ccc1c313925ef5d6ced2308a6a6942151ba33b7e7928a54308c5cadc883c0d4a',
    'csp': '4671fe108bb5fc61fe66c403b7e13dd289c9e1d41c3667c21489ef1d48512786',
    'se1': '362baaac071fe237ffbff6f1bf1d637dfdc309ff164dd05a99eb54526f4917b0',
    'se2': '768c83ec0c476fb2675c7da0bd1117701f343e964387f1c6fb033ff277750e49',
    'se3': '21a65dcb5a79b77623c02dff3901809bf8521d1f23489b4b7f2c97adb7221128',
    'se_play_list': '9929fe2b68e4679577bc409939e83a2caf7657387d40e98eb66e7bd3b998e212',
    'se_play_mord': 'f7d0cdfad93c877dbd616ba4f6569257c7c2fc6680d93a278411da80abfae694',
}


def coordinates(codec, document):
    # A slash followed by whitespace is a literal in Ponscripter.
    lines = codec.stock._serialize(document.raw).decode('utf-8-sig').splitlines()
    by_line = defaultdict(list)
    for unit in document.units:
        by_line[int(UNIT_KEY.fullmatch(unit.key)[1]) - 1].append(unit)
    return lines, by_line


def paired_heading(lines, by_line, position):
    ja = COLOR_JP.fullmatch(lines[position - 1])
    en = COLOR_EN.fullmatch(lines[position])
    rows = by_line.get(position, ())
    if (ja is not None and en is not None and (ja['color'] or '').casefold() == (en['color'] or '').casefold()
            and len(rows) == 1 and rows[0].source == en['label'] + ':'):
        label = ja['label'].strip()
        if any(character.isalpha() for character in label):
            return label
    return None


def delimiter_count(text, opener):
    return len(text) - len(text.lstrip(opener))


def covered_pairs(text, first, last):
    depth = delimiter_count(text, first)
    if not 1 <= depth <= 3 or not text.endswith(last * depth):
        return 0
    inside = text[depth:-depth]
    return depth if inside and not any(marker in inside for marker in QUOTES) else 0


def explicit_quotes(lines, by_line):
    for position in range(1, len(lines) - 2):
        label = paired_heading(lines, by_line, position)
        if label is None:
            continue
        ja = STANDALONE_JP.fullmatch(lines[position + 1].lstrip())
        en = STANDALONE_EN.fullmatch(lines[position + 2].lstrip())
        rows = by_line.get(position + 2, ())
        if not ja or not en or not rows or any(unit.speaker for unit in rows) or ja['end'] != en['end']:
            continue
        quote = ja['quote']
        last = QUOTE_PAIRS.get(quote[0])
        if last is None:
            continue
        depth = covered_pairs(quote, quote[0], last)
        first_text, last_text = rows[0].source.lstrip(), rows[-1].source.rstrip()
        if (depth == 0 or delimiter_count(first_text, '"') != depth
                or delimiter_count(last_text[::-1], '"') != depth):
            continue
        yield ('same_line_closed_slash' if depth == 1 else 'same_line_nested'), tuple(row.key for row in rows), label


def fragment(lines, by_line, position, ja_end):
    ja = JP_FRAGMENT.fullmatch(lines[position].lstrip())
    en = EN_FRAGMENT.fullmatch(lines[position + 1].lstrip())
    rows = by_line.get(position + 1, ())
    if not ja or not en or ja['end'] != en['end'] or not rows:
        return None
    text = ja['text']
    closed = text.endswith(ja_end)
    if any(mark in (text[:-1] if closed else text) for mark in QUOTES):
        return None
    if (not closed and ja['end'] != '/') or any(row.source.lstrip().startswith('"') for row in rows):
        return None
    if rows[-1].source.rstrip().endswith('"') != closed:
        return None
    return closed, rows


def validated_effects(lines):
    """Allow named local macros only when their complete support blocks match."""
    labels = [(index, line.strip()[1:].casefold()) for index, line in enumerate(lines)
              if line.strip().startswith('*')]
    observed = [(name, sha256('\n'.join(lines[index + 1:stop]).encode()).hexdigest())
                for ((index, name), (stop, _)) in zip(labels, labels[1:]) if name in EFFECT_BLOCKS]
    return len(observed) == len(EFFECT_BLOCKS) and dict(observed) == EFFECT_BLOCKS


def controlled_quotes(document, lines, by_line):
    known_effects = validated_effects(lines)
    for heading in document.state:
        if heading.closed:
            continue
        anchor = int(UNIT_KEY.fullmatch(heading.key)[1]) - 1
        marker = lines[anchor + 1].lstrip()[6]
        ja_end = QUOTE_PAIRS[marker]
        label = by_line[anchor + 2][0].speaker
        following = []
        effects = 0
        local_effects = 0
        position = anchor + 3
        stop = min(len(lines) - 1, position + 40)
        while position < stop:
            line = lines[position].strip()
            if not line or line.startswith(';'):
                position += 1
                continue
            if SAFE_COMMANDS.fullmatch(line):
                effects += 1
                position += 1
                continue
            if known_effects and PINNED_EFFECTS.fullmatch(line):
                local_effects += 1
                position += 1
                continue
            pair = fragment(lines, by_line, position, ja_end)
            if pair is None:
                break
            closed, rows = pair
            if any(row.speaker and row.speaker != label for row in rows):
                break
            following.extend(row.key for row in rows if not row.speaker)
            if closed:
                if following:
                    group = ('continued_after_pinned_effect' if local_effects else
                             'continued_after_builtin_effect' if effects else 'adjacent_through_layout')
                    yield group, tuple(following), label
                break
            position += 2


def extra_groups(codec, document):
    lines, by_line = coordinates(codec, document)
    return tuple(explicit_quotes(lines, by_line)) + tuple(controlled_quotes(document, lines, by_line))


class CiconiaControlledCues(CiconiaAuthoredSpeaker):
    @staticmethod
    def validate_config(config):
        if config != CONFIG:
            CiconiaAuthoredSpeaker.validate_config(config)

    def parse(self, raw, config):
        if config != CONFIG:
            return super().parse(raw, config)
        base = super().parse(raw, CLOSING_CFG)
        assigned = {}
        for _, keys, label in extra_groups(self, base):
            for key in keys:
                require(assigned.get(key, label) == label, 'speaker_boundary', 'Overlapping Ciconia speaker evidence differs')
                assigned[key] = label
        return replace(base, units=tuple(replace(unit, speaker=assigned[unit.key]) if unit.key in assigned else unit
                                         for unit in base.units))

    def render(self, document, translations, config):
        if config != CONFIG:
            return super().render(document, translations, config)
        snapshot = image(document)
        require(image(self.parse(document.raw, CONFIG)) == snapshot, 'snapshot',
                'Original controlled Ciconia cue snapshot differs')
        base = super().parse(document.raw, CLOSING_CFG)
        raw = super().render(base, translations, CLOSING_CFG)
        fresh = super().parse(raw, CLOSING_CFG)
        require(extra_groups(self, base) == extra_groups(self, fresh), 'speaker_boundary',
                'Keep both sides of the explicitly attributed Ciconia quotation')
        require(image(document) == snapshot, 'snapshot', 'Controlled Ciconia cue snapshot changed during export')
        return raw
