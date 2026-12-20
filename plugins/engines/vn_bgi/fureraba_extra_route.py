# SPDX-License-Identifier: GPL-3.0-only
"""Expose six exact route text windows while leaving opaque bytes fixed."""

from collections.abc import Mapping

from .fureraba_extra_prologue import EMPTY_PREFIX, acceptable, bounded
from .literal_runs import BgiLiteralRuns, Run
from .scenario import fail
from .terminal_d015_private import key


PAIR_AND_SPACE = 'bfe646b34ee25ff6ee4725b88db8276b3855c8896f74b8c0e6d0a7ad2170281e'
OPAQUE_PREFIX = '33f0dbac46b96effdfccbdaf6c9dd97e461ede0900ae0329bac211377cf92f82'
SCOPES = {
    'b_days_0517': (19264, (0, 6, EMPTY_PREFIX, PAIR_AND_SPACE)),
    'b_days_0612': (11692, (0, 8, EMPTY_PREFIX, '06dc45c0b00d785d5d8a6fa6f15f234ec08a4c02a73d94b222cd4d90845ba915')),
    'b_days_0621': (17624, (3, 7, OPAQUE_PREFIX, '98fd634774d85a433b7ac17b4a51bcea2188d007d127f1506f2a80cab1785ede')),
    'b_himari_insert01': (84256, (0, 6, EMPTY_PREFIX, PAIR_AND_SPACE)),
    'r_himari_04': (68048, (3, 10, OPAQUE_PREFIX, '49b678ebce4937e2be8f51a9ebe187878611e0503d4e123ca856caf672d83766')),
    'r_himari_06': (86100, (0, 6, EMPTY_PREFIX, PAIR_AND_SPACE)),
}


class FurerabaExtraRouteRuns(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-extra-route-d015'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant', 'envelope', 'member'}:
            fail('config', 'Select an exact Fureraba route text scope')
        if type(config['member']) is not str or config['member'] not in SCOPES or config['envelope'] != 'dsc1':
            fail('config', 'Select a verified Fureraba route member')
        BgiLiteralRuns.validate_config({name: config[name] for name in ('variant', 'envelope')})

    def parts(self, text, raw, relative, config):
        position, scope = SCOPES[config['member']]
        if relative != position:
            return super().parts(text, raw, relative, config)
        bounds = bounded(raw, scope)
        if bounds is None or text.encode('cp932') != raw:
            return ()
        start, stop = bounds
        return ((Run(key(relative), start, stop), raw[start:stop].decode('ascii')),)

    def parse(self, raw, config):
        parsed = super().parse(raw, config)
        position, _ = SCOPES[config['member']]
        if not any(row.key == key(position) for row in parsed.units):
            fail('structure', 'The expected fixed route bytes and nearby ASCII prose were not found')
        return parsed

    def render(self, document, translations, config):
        self.validate_config(config)
        position, _ = SCOPES[config['member']]
        selected = key(position)
        if isinstance(translations, Mapping) and selected in translations and not acceptable(translations[selected]):
            fail('text', 'Use printable ASCII prose. The surrounding native pairs and punctuation remain fixed.')
        return super().render(document, translations, config)
