# SPDX-License-Identifier: GPL-3.0-only
"""Project the exact bilingual quote roles independently verified against stock."""

from dataclasses import replace

from scriptneko.sdk import FormatError

from .exact_himeko_cue import ExactHimekoCue


FORMAT = 'vn_narcissu_native:authored-quote-voice-roles-exact-bilingual-actor-cues'
ROLES = {
    'en': {
        'line-44904-control-0': 'Himeko Shinohara',
        'line-44920-control-0': 'Himeko Shinohara',
        'line-45178-control-0': 'Setsumi’s Mother',
        'line-48346-control-0': 'Himeko Shinohara',
        'line-49065-control-0': 'Setsumi’s Mother',
        'line-51225-control-0': 'Setsumi’s Mother',
        'line-52386-control-0': 'Himeko Shinohara',
        'line-53274-control-0': 'Himeko Shinohara',
        'line-59201-control-0': 'Himeko Shinohara',
        'line-59937-control-0': 'Setsumi’s Mother',
        'line-61579-control-0': 'Setsumi’s Mother',
        'line-61614-control-0': 'Setsumi’s Mother',
        'line-66262-control-0': 'Himeko Shinohara',
        'line-66494-control-0': 'Himeko Shinohara',
    },
    'ja': {
        'line-11407-control-1': '篠原姫子',
        'line-11959-control-1': 'セツミのお母さん',
        'line-13565-control-1': 'セツミのお母さん',
        'line-14449-control-1': '篠原姫子',
        'line-15122-control-1': '篠原姫子',
        'line-19457-control-1': '篠原姫子',
        'line-19982-control-1': 'セツミのお母さん',
        'line-21180-control-1': 'セツミのお母さん',
        'line-21210-control-1': 'セツミのお母さん',
        'line-24814-control-1': '篠原姫子',
        'line-25009-control-1': '篠原姫子',
        'line-8973-control-1': '篠原姫子',
        'line-8985-control-1': '篠原姫子',
        'line-9153-control-1': 'セツミのお母さん',
    },
}


class ExactBilingualCues:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def __init__(self):
        self.previous = ExactHimekoCue()

    def parse(self, raw, configuration):
        current = self.previous.parse(raw, configuration)
        actor = ROLES[configuration['source_locale']]
        selected = tuple(unit for unit in current.units if unit.key in actor)
        if len(selected) != len(actor) or any(unit.speaker is not None for unit in selected):
            raise FormatError('metadata', 'The exact Narcissu bilingual actor cue scope changed')
        return replace(current, format_id=FORMAT, units=tuple(
            replace(unit, speaker=actor[unit.key]) if unit.key in actor else unit for unit in current.units))

    def render(self, document, targets, configuration):
        previous = self.previous.parse(document.raw, configuration)
        if self.parse(document.raw, configuration) != document:
            raise FormatError('snapshot', 'The exact Narcissu bilingual actor projection changed')
        return self.previous.render(previous, targets, configuration)
