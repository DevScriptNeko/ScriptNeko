# SPDX-License-Identifier: GPL-3.0-only
"""Keep exact bilingual quotation attribution across native graphic changes."""

from collections import Counter
from dataclasses import replace
import re

from . import ciconia_controlled_cues as previous
from .ciconia_authored_speaker import image, require


CONFIG = {'variant': 'ciconia-wh-en-xor84-paired-display-continuations-v7'}
COLOR_BACKGROUNDS = frozenset(('black', 'white'))
BACKGROUND = re.compile(r'bg (?P<name>[a-z][a-z0-9_]*),(?:0|1|28|80)')
SPRITE = re.compile(r'lsp [0-9]{1,3},":f;bmp\\tati\\[a-z0-9_\\]+\.png",-?[0-9]{1,4},-?[0-9]{1,4}')
STRING_ALIAS = re.compile(r'stralias\s+([a-z][a-z0-9_]*)\s*,\s*"([^"\r\n]*)"(?:\s*;.*)?', re.I)
LITERAL_BACKGROUND = re.compile(r':b;bmp\\background\\[a-z0-9_\\]+\.(?:png|jpg)', re.I)
OVERRIDE = re.compile(r'(?:^|:)\s*defsub\s+(?:bg|lsp)(?=\s|:|;|$)', re.I)


def graphic_aliases(lines):
    # Commands in the supported subset are built-ins. An unexpected local
    # override invalidates the extension even if the spelling still matches.
    define = next((index for index, line in enumerate(lines) if line.strip().casefold() == '*define'), None)
    if define is None:
        return None
    start = next((index for index in range(define + 1, len(lines)) if lines[index].strip().casefold() == 'game'), None)
    if start is None:
        return None
    preamble = [line.strip() for line in lines[define:start] if not line.lstrip().startswith(';')]
    if any(OVERRIDE.search(line) for line in preamble):
        return None
    aliases = [match.groups() for line in preamble if (match := STRING_ALIAS.fullmatch(line))]
    counts = Counter(name.casefold() for name, _ in aliases)
    return frozenset(name for name, value in aliases if counts[name.casefold()] == 1 and LITERAL_BACKGROUND.fullmatch(value))


def display_type(line, aliases):
    if (background := BACKGROUND.fullmatch(line)) and background['name'] in COLOR_BACKGROUNDS | aliases:
        return 'bg'
    if SPRITE.fullmatch(line):
        return 'lsp'
    return None


def groups(codec, document):
    lines, by_line = previous.coordinates(codec, document)
    aliases = graphic_aliases(lines)
    if aliases is None or not previous.validated_effects(lines):
        return ()
    result = []
    for heading in document.state:
        if heading.closed:
            continue
        anchor = int(previous.UNIT_KEY.fullmatch(heading.key)[1]) - 1
        closer = previous.QUOTE_PAIRS[lines[anchor + 1].lstrip()[6]]
        actor = by_line[anchor + 2][0].speaker
        keys, graphics = [], []
        cursor = anchor + 3
        stop = min(len(lines) - 1, cursor + 40)
        while cursor < stop:
            line = lines[cursor].strip()
            if not line or line.startswith(';') or previous.SAFE_COMMANDS.fullmatch(line) or previous.PINNED_EFFECTS.fullmatch(line):
                cursor += 1
                continue
            if kind := display_type(line, aliases):
                graphics.append(kind)
                cursor += 1
                continue
            native = previous.fragment(lines, by_line, cursor, closer)
            if native is None:
                break
            closed, rows = native
            if any(row.speaker not in (None, actor) for row in rows):
                break
            keys.extend(row.key for row in rows if not row.speaker)
            if closed:
                if keys and tuple(graphics) in (('bg',), ('bg', 'bg'), ('lsp',)):
                    result.append((heading.key, tuple(graphics), tuple(keys), actor))
                break
            cursor += 2
    return tuple(result)


class CiconiaDisplayCues(previous.CiconiaControlledCues):
    @staticmethod
    def validate_config(config):
        if config != CONFIG:
            previous.CiconiaControlledCues.validate_config(config)

    def parse(self, raw, config):
        if config != CONFIG:
            return super().parse(raw, config)
        base = super().parse(raw, previous.CONFIG)
        assigned = {}
        for _, _, keys, actor in groups(self, base):
            for key in keys:
                require(assigned.get(key, actor) == actor, 'speaker_boundary', 'Overlapping display cues disagree')
                assigned[key] = actor
        return replace(base, units=tuple(replace(unit, speaker=assigned[unit.key]) if unit.key in assigned else unit
                                         for unit in base.units))

    def render(self, document, translations, config):
        if config != CONFIG:
            return super().render(document, translations, config)
        snapshot = image(document)
        require(image(self.parse(document.raw, CONFIG)) == snapshot, 'snapshot', 'The original display cue snapshot differs')
        original = super().parse(document.raw, previous.CONFIG)
        raw = super().render(original, translations, previous.CONFIG)
        reopened = super().parse(raw, previous.CONFIG)
        require(groups(self, original) == groups(self, reopened), 'speaker_boundary',
                'Keep the original bilingual quotation across the graphic commands')
        require(image(document) == snapshot, 'snapshot', 'Display cue snapshot changed during export')
        return raw
