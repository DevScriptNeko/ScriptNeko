# SPDX-License-Identifier: GPL-3.0-only
"""Detached, exact Fureraba interior-glyph prose window."""

from collections.abc import Mapping
import re

from .literal_runs import Run
from .scenario import fail
from .terminal_d606_private import ATOM, PLAIN, WORDS, FurerabaTerminalGlyphRuns


INTERIOR_SLOT = 0x36d08
KEY = f'message-{INTERIOR_SLOT:08x}-part-000'
LEADING = b'" '
TRAILING = b'!\x81@'
PREFIX = re.compile(rb"""[A-Za-z0-9 .,!?;'"-]{12}""")


def window(raw):
    head, atom, tail = raw.partition(ATOM)
    if not atom or not PREFIX.fullmatch(head) or raw.count(ATOM) != 1:
        return None
    if not tail.startswith(LEADING) or not tail.endswith(TRAILING):
        return None
    prose = WORDS.fullmatch(tail[len(LEADING):-len(TRAILING)])
    if not prose:
        return None
    offset = len(head) + len(atom) + len(LEADING)
    return offset + prose.start(2), offset + prose.end(2)


class FurerabaInteriorGlyphRuns(FurerabaTerminalGlyphRuns):
    format_id = 'vn_bgi:scenario1-fureraba-interior-d606-private'

    @staticmethod
    def validate_config(config):
        FurerabaTerminalGlyphRuns.validate_config(config)
        if config['terminal_slot'] != '00036cb0':
            fail('config', 'Select the original Rina terminal message alongside the interior message')

    def parts(self, text, raw, relative, config):
        if relative != INTERIOR_SLOT:
            return super().parts(text, raw, relative, config)
        bounds = window(raw)
        if bounds is None or text.encode('cp932') != raw:
            return ()
        start, stop = bounds
        return ((Run(KEY, start, stop), raw[start:stop].decode('ascii')),)

    def parse(self, raw, config):
        result = super().parse(raw, config)
        if not any(row.key == KEY for row in result.units):
            fail('structure', 'The expected fixed glyph and surrounding ASCII prose were not found')
        return result

    def render(self, document, translations, config):
        if isinstance(translations, Mapping) and KEY in translations:
            value = translations[KEY]
            if type(value) is not str or not PLAIN.fullmatch(value) or value != value.rstrip(' '):
                fail('text', 'Use plain ASCII prose. The surrounding native glyph and punctuation remain fixed.')
        return super().render(document, translations, config)
