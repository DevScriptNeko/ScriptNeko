# SPDX-License-Identifier: GPL-3.0-only
"""Expose two exact Fureraba prose windows without editing opaque neighbors."""

from collections.abc import Mapping
import re

from .literal_runs import BgiLiteralRuns, Run
from .scenario import fail
from .terminal_d015_private import FurerabaTerminalPairRuns, MARKER, PAIR, SLOTS, key, span
from .terminal_d606_private import PLAIN, WORDS


SLOTS_ADDED = {'a_prologue01': 143216, 'a_prologue02': 48784}
EXACT_SUFFIX = b'!!<'
END_PUNCTUATION = re.compile(rb'[.!?]+\x81@\Z')


def prose_bounds(raw, member):
    if member == 'a_prologue01':
        return span(raw, EXACT_SUFFIX)
    if not raw.startswith(MARKER) or raw.count(PAIR) != 2:
        return None
    phrase = raw[len(MARKER):]
    punctuation = END_PUNCTUATION.search(phrase)
    prose = WORDS.fullmatch(phrase[:punctuation.start()]) if punctuation else None
    if prose is None:
        return None
    start, stop = prose.span(2)
    return start + len(MARKER), stop + len(MARKER)


class FurerabaEdgePairRuns(FurerabaTerminalPairRuns):
    """Keep the old terminal windows and two further fixed-edge operands."""

    format_id = 'vn_bgi:scenario1-fureraba-edge-d015'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant', 'envelope', 'member'}:
            fail('config', 'Select an exact Fureraba edge-pair scope')
        member = config['member']
        if type(member) is not str or member not in SLOTS_ADDED or config['envelope'] != 'dsc1':
            fail('config', 'Select a verified Fureraba scenario member')
        BgiLiteralRuns.validate_config({name: config[name] for name in ('variant', 'envelope')})

    def parts(self, text, raw, relative, config):
        member = config['member']
        if relative != SLOTS_ADDED[member]:
            parent = super().parts if member in SLOTS else None
            return parent(text, raw, relative, config) if parent else BgiLiteralRuns.parts(self, text, raw, relative, config)
        bounds = prose_bounds(raw, member)
        if bounds is None or text.encode('cp932') != raw:
            return ()
        start, stop = bounds
        return ((Run(key(relative), start, stop), raw[start:stop].decode('ascii')),)

    def parse(self, raw, config):
        parsed = BgiLiteralRuns.parse(self, raw, config)
        member = config['member']
        expected = {*SLOTS.get(member, {}), SLOTS_ADDED[member]}
        if not {key(slot) for slot in expected} <= {row.key for row in parsed.units}:
            fail('structure', 'The expected fixed pairs and surrounding ASCII prose were not found')
        return parsed

    def render(self, document, translations, config):
        self.validate_config(config)
        member = config['member']
        selected = key(SLOTS_ADDED[member])
        if isinstance(translations, Mapping) and selected in translations:
            value = translations[selected]
            if type(value) is not str or not PLAIN.fullmatch(value) or value != value.rstrip(' '):
                fail('text', 'Use plain ASCII prose. The surrounding native pairs and punctuation remain fixed.')
        if member in SLOTS:
            return super().render(document, translations, config)
        return BgiLiteralRuns.render(self, document, translations, config)
