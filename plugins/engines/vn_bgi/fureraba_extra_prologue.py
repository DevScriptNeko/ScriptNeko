# SPDX-License-Identifier: GPL-3.0-only
"""Expose exact additional Fureraba prologue prose while preserving opaque pairs."""

from collections.abc import Mapping
from hashlib import sha256

from .fureraba_edge_d015 import FurerabaEdgePairRuns
from .scenario import fail
from .literal_runs import Run
from .terminal_d015_private import key
from .terminal_d606_private import PLAIN


PAIR_PREFIX = '27a523505fb29bfc7e786b7c4aa31333083eaf8bbda79a65b2e612ca95c7ba3b'
EMPTY_PREFIX = sha256(b'').hexdigest()
SCOPES = {
    'a_prologue01': {
        124032: (4, 4, PAIR_PREFIX, '80be3af3d91081d1932042b28fb7c139bd1538a30bd43e52922c2760460867b3'),
    },
    'a_prologue02': {
        36064: (4, 3, PAIR_PREFIX, '87995efae6ca2c96131daf1079158065c90fd1e28acdcdace71658a0380a408c'),
        40972: (4, 4, PAIR_PREFIX, '1f892d2f9b28d23dcce7a58e60215ab3a0019f60cb30b39ccaab60ef056defba'),
        125216: (0, 6, EMPTY_PREFIX, 'bfe646b34ee25ff6ee4725b88db8276b3855c8896f74b8c0e6d0a7ad2170281e'),
    },
}


def bounded(raw, scope):
    start, tail, prefix_hash, suffix_hash = scope
    stop = len(raw) - tail
    if start >= stop or sha256(raw[:start]).hexdigest() != prefix_hash or sha256(raw[stop:]).hexdigest() != suffix_hash:
        return None
    body = raw[start:stop]
    return (start, stop) if body.isascii() and acceptable(body.decode('ascii')) else None


def acceptable(text):
    return type(text) is str and PLAIN.fullmatch(text) and text == text.rstrip(' ')


class FurerabaExtraPrologueRuns(FurerabaEdgePairRuns):
    """Keep the original prologue edits and add four native ASCII runs."""

    format_id = 'vn_bgi:scenario1-fureraba-extra-prologue-d015'

    def parts(self, text, raw, relative, config):
        scope = SCOPES[config['member']].get(relative)
        if scope is None:
            return super().parts(text, raw, relative, config)
        bounds = bounded(raw, scope)
        if bounds is None or text.encode('cp932') != raw:
            return ()
        start, stop = bounds
        return ((Run(key(relative), start, stop), raw[start:stop].decode('ascii')),)

    def parse(self, raw, config):
        parsed = super().parse(raw, config)
        if not set(map(key, SCOPES[config['member']])) <= {row.key for row in parsed.units}:
            fail('structure', 'The expected fixed prologue pairs and nearby ASCII prose were not found')
        return parsed

    def render(self, document, translations, config):
        self.validate_config(config)
        selected = set(map(key, SCOPES[config['member']]))
        if isinstance(translations, Mapping) and any(
                not acceptable(translations[unit]) for unit in selected & translations.keys()):
            fail('text', 'Use printable ASCII prose. The surrounding native pairs and punctuation remain fixed.')
        return super().render(document, translations, config)
