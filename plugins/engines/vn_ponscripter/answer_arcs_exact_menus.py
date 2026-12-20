# SPDX-License-Identifier: GPL-3.0-only
"""Detached codec for exact Answer Arcs save headings and regular menu choices."""

from dataclasses import replace
import re
from unicodedata import category

from .answer_arcs_marked_prefix import AnswerArcsMarkedPrefix, CONFIG, protected_digest
from .scenario import LITERAL_HASH_CONFIG, MAX_UNITS, UminekoWHScenario
from scriptneko.sdk import FormatError, Unit


VARIANT = dict(CONFIG, variant='umineko-wh-en-marked-and-menus-v1')
SAVE = re.compile(r'[ \t]*savename[ \t]+"([^"]+)","([^"]+)","([^"]+)"[ \t]*')
CHOICE = re.compile(r'[ \t]*select[ \t]+"([^"]+)",\*([A-Za-z0-9_]+),"([^"]+)",\*([A-Za-z0-9_]+)[ \t]*')
MENU_SITES = {
    309564: ('patch-choice-first', '^', ('usingpatchskip', 'notusingpatchskip')),
    309716: ('patch-choice-second', '^', ('usingpatchskip', 'notusingpatchskip')),
    309819: ('patch-choice-third', '^', ('usingpatchskip', 'notusingpatchskip')),
    310179: ('chapter-jump-ja', '\u3000' * 5, ('scenario_jump_name', 'scenario_start')),
    310181: ('chapter-jump-en', '^~c4~', ('scenario_jump_name', 'scenario_start')),
}
KEYS = frozenset(f'menu-{name}-{position}' for name in ('save', *(row[0] for row in MENU_SITES.values()))
                 for position in range(1, 4 if name == 'save' else 3))
CONTROL_CHARS = frozenset('^@\\_~{}%$#"')
PROTECTED = '0b5c1b0b96aff38fedd82b028b6fea19885613da30dea4cf9ec122c67ded0add'


def allowed(value):
    return (0 < len(value) <= 144 and value == value.strip()
            and all(category(ch)[0] in 'LMNPS' or ch == ' ' for ch in value)
            and not CONTROL_CHARS.intersection(value))


def menu_spans(text):
    result = []
    offset = 0
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        body = line.rstrip('\r\n')
        if number == 49:
            match = SAVE.fullmatch(body)
            if match is None:
                raise FormatError('lineage', 'The exact three save headings are required')
            name, prefix, groups = 'save', '', (1, 2, 3)
        elif number in MENU_SITES:
            name, prefix, labels = MENU_SITES[number]
            match = CHOICE.fullmatch(body)
            if match is None or (match[2], match[4]) != labels:
                raise FormatError('lineage', 'The exact menu destinations are required')
            groups = (1, 3)
        else:
            offset += len(line)
            continue
        for position, group in enumerate(groups, 1):
            low, high = match.span(group)
            low += len(prefix)
            label = body[low:high]
            low += len(label) - len(label.lstrip(' '))
            high -= len(label) - len(label.rstrip(' '))
            if not match[group].startswith(prefix) or not allowed(body[low:high]):
                raise FormatError('lineage', 'The original choice layout prefix and readable label are required')
            result.append((f'menu-{name}-{position}', offset + low, offset + high))
        offset += len(line)
    if {key for key, _, _ in result} != KEYS:
        raise FormatError('lineage', 'The expected native menu fields are missing')
    return tuple(result)


def extended_document(document):
    extra = menu_spans(document.state.text)
    spans = tuple(sorted((*document.state.spans, *extra), key=lambda row: row[1]))
    if len(spans) > MAX_UNITS or any(left[2] > right[1] for left, right in zip(spans, spans[1:])):
        raise FormatError('lineage', 'The dialogue and menu ranges may not overlap')
    units = document.units + tuple(Unit(key=key, source=document.state.text[low:high], order=order)
                                   for order, (key, low, high) in enumerate(extra, len(document.units)))
    return replace(document, units=units, state=replace(document.state, spans=spans))


class AnswerArcsExactMenus(AnswerArcsMarkedPrefix):
    format_id = 'vn_ponscripter:umineko-wh-en-dialogue-and-exact-menus'

    @staticmethod
    def validate_config(config):
        if config != VARIANT:
            raise FormatError('config', 'Select the exact Answer Arcs dialogue and menu format')

    def _parse(self, raw, config):
        document = extended_document(UminekoWHScenario._parse(self, raw, config))
        if protected_digest(document.state) != PROTECTED:
            raise FormatError('lineage', 'Noneditable Answer Arcs command or source bytes changed')
        return document

    def render(self, document, translations, config):
        self.validate_config(config)
        return UminekoWHScenario.render(self, document, translations, LITERAL_HASH_CONFIG)
