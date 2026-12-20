# SPDX-License-Identifier: GPL-3.0-only
"""Project exact source-identified Rei speakers without writing name operands."""

from dataclasses import replace
from hashlib import sha256

from .compiled import CONTROLS, MGScriptCompiled
from scriptneko.sdk import FormatError


BATSUKOISHI = '19e348302d23b9e393145c8a93914508de1fb7441c6ffce9832e15d516467949'
SAIKOROSHI = '78501e6f3513008c9929dd3366aab91410960c2664a7ffd46299b10e429ed326'
TURNS = {BATSUKOISHI: (683, '大石', 'Ooishi'), SAIKOROSHI: (908, '梨花', 'Rika')}
STRUCTURES = {
    'en': {
        '3f9806d9cce8fa1e758765bd3d178845fbf04b5b59cd3b106fa5f0656c4f6969': BATSUKOISHI,
        '2e9c1cf6061dda6c0bbca8799e72dedc108d8cd974a262069fd6aff5b06319e8': SAIKOROSHI,
    },
    'ja': {
        'f9a2b7e50c21e63bc156de263c712604482425e2f67caf5661bc1eebdb627d39': BATSUKOISHI,
        '6e5318e66ef7604044dd53766d354b281965452b1a51706738f6c639ba3185fe': SAIKOROSHI,
    },
}


def structural_fingerprint(native, config):
    """Normalize only selected-language literals using the same native relocator."""
    placeholder = {unit.key: 'SN ' + ' '.join(CONTROLS.findall(unit.source)) for unit in native.units}
    return sha256(MGScriptCompiled().render(native, placeholder, config)).hexdigest()


class SelfIdentifiedRei(MGScriptCompiled):
    format_id = 'vn_mgscript:rei-self-identified-turns'

    @staticmethod
    def validate_config(config):
        MGScriptCompiled.validate_config(config)
        if config['contract'] != '1941110':
            raise FormatError('config', 'Select the original Steam Higurashi Rei edition.')

    def parse(self, raw, config):
        self.validate_config(config)
        native = super().parse(raw, config)
        turn = TURNS.get(sha256(raw).hexdigest())
        if turn is None:
            structure = structural_fingerprint(native, config)
            turn = TURNS.get(STRUCTURES[config['language']].get(structure))
        if turn is None:
            raise FormatError('identity', 'This Higurashi Rei script differs outside the reviewed dialogue literals.')
        start, japanese, english = turn
        speaker = japanese if config['language'] == 'ja' else english
        keys = {f'line-{number:06d}' for number in range(start, start + 3)}
        selected = {unit.key: unit for unit in native.units if unit.key in keys}
        if selected.keys() != keys or any(unit.speaker for unit in selected.values()):
            raise FormatError('identity', 'The reviewed dialogue keys or native speaker operands differ.')
        return replace(native, format_id=self.format_id, units=tuple(replace(unit, speaker=speaker)
                       if unit.key in selected else unit for unit in native.units))

    def render(self, document, translations, config):
        projection = self.parse(document.raw, config)
        if document != projection or document.state != projection.state:
            raise FormatError('snapshot', 'The source speaker projection changed.')
        native = super().parse(document.raw, config)
        return super().render(native, translations, config)
