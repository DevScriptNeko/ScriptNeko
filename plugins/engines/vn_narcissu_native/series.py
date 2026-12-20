# SPDX-License-Identifier: GPL-3.0-only
"""Verified role projections for the two exact Steam 264380 display branches.

The index is tied to the reviewed control-flow skeleton. It contains only
physical targets and intra-line spans, with no dialogue or audio. A channel
or a filename alone cannot identify a speaker in this script. In particular,
channel 0 is shared, channel 4 serves two roles and mixers 2 and 3 disagree.
The audit checked the authored role series, their bilingual identity cues
and their exact target rows. Only the indexed display spans are named.
"""

from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType

from scriptneko.sdk import FormatError
from .bounded_literals import CompleteScriptLiterals

FORMAT = 'vn_narcissu_native:qualified-voice-series'
_INDEX_SHA256 = '53fca4c3c403f54432dcce198ee7788202820a5e80a1cd99a7ab89cc7d0f7ca3'
_ROLES = {
    'en': ('Setsumi Sakura', 'Himeko Shinohara', 'Chihiro Shinohara',
           'Yuka Akishima', 'Setsumi’s Mother', 'Onna no ko (little girl)'),
    'ja': ('セツミ', '姫子', '千尋', '優花', 'セツミのお母さん', '女の子'),
}


@lru_cache(maxsize=2)
def _scope(locale):
    with Path(__file__).with_name('series_index.json').open('rb') as index:
        data = index.read(65537)
    if len(data) > 65536 or sha256(data.replace(b'\r\n', b'\n')).hexdigest() != _INDEX_SHA256:
        raise FormatError('metadata', 'Narcissu verified voice index changed')
    keys = {}
    for actor, spans in zip(_ROLES[locale], json.loads(data)[locale], strict=True):
        for control, numbers in spans.items():
            for line in numbers:
                key = f'line-{line}-control-{control}'
                if key in keys:
                    raise FormatError('metadata', 'Ambiguous Narcissu voice target')
                keys[key] = actor
    return MappingProxyType(keys)


class QualifiedVoiceSeries:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def parse(self, raw, config):
        source = CompleteScriptLiterals().parse(raw, config)
        index = _scope(config['source_locale'])
        if not index.keys() <= {u.key for u in source.units}:
            raise FormatError('metadata', 'Narcissu voice target is absent')
        units = tuple(replace(u, speaker=index[u.key]) if u.key in index else u
                      for u in source.units)
        return replace(source, format_id=FORMAT, units=units)

    def render(self, document, targets, config):
        if self.parse(document.raw, config) != document:
            raise FormatError('snapshot', 'Narcissu verified speaker bindings changed')
        parent = CompleteScriptLiterals()
        return parent.render(parent.parse(document.raw, config), targets, config)
