# SPDX-License-Identifier: GPL-3.0-only
"""Expose prose beside two preserved punctuation clusters in one Fureraba call."""

from collections.abc import Mapping
import re

from .fureraba_extra_prologue import acceptable
from .literal_runs import BgiLiteralRuns, OPAQUE_VARIANT, Run
from .scenario import fail


POSITION = 25708
ANCHOR = rb" \#\$%\^ING "
PROSE = rb"([A-Za-z0-9][A-Za-z0-9 .,!?;'\-]{0,255}?)"
PATTERN = re.compile(PROSE + ANCHOR + PROSE + ANCHOR + PROSE + rb"\x81\x40")
KEYS = tuple(f'message-{POSITION:08x}-part-{number:03d}' for number in range(3))


class FurerabaFixedPunctuationRuns(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-fixed-punctuation'

    @staticmethod
    def validate_config(config):
        BgiLiteralRuns.validate_config(config)
        if config['variant'] != OPAQUE_VARIANT or config['envelope'] != 'dsc1':
            fail('config', 'Select the original Fureraba route configuration')

    def parts(self, text, raw, relative, config):
        if relative != POSITION:
            return super().parts(text, raw, relative, config)
        match = PATTERN.fullmatch(raw)
        if not match or not all(acceptable(value.decode('ascii')) for value in match.groups()):
            return ()
        return tuple(
            (Run(key, *match.span(index)), match[index].decode('ascii'))
            for index, key in enumerate(KEYS, start=1)
        )

    def parse(self, raw, config):
        document = super().parse(raw, config)
        if not set(KEYS) <= {unit.key for unit in document.units}:
            fail('structure', 'The expected fixed Fureraba punctuation and surrounding prose were not found')
        return document

    def render(self, document, translations, config):
        self.validate_config(config)
        if isinstance(translations, Mapping):
            for key in KEYS:
                if key in translations and not acceptable(translations[key]):
                    fail('text', 'Use printable ASCII prose around the fixed punctuation')
        return super().render(document, translations, config)
