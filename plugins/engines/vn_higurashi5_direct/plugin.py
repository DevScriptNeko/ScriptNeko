# SPDX-License-Identifier: GPL-3.0-only
"""Editor-only attribution of a bounded, corroborated stock MGSC quotation."""
from dataclasses import replace
from hashlib import sha256

from plugins.vn_mgscript import compiled
from scriptneko.sdk import Document, FormatError


APP = '577480'
MEMBER = '_meak_016_2.mg'
FORMAT = 'vn_higurashi5_direct:compiled-turn'
FINGERPRINT = '8ca3db92b2c4cb9492f2ec186d7d554b1e05d4adc0f3adc036e1a00c466db38d'
LABELS = {f'line-{ordinal:06d}':'富竹' for ordinal in (54, 55, 56)}


def native_config(language):
    return {'variant':compiled.VARIANT, 'contract':APP, 'language':language}


def canonical_script(raw, codec):
    # Normalize the two editable slots with the native writer. Positions,
    # unaffected operands, structural controls and functions remain in the pin.
    for language in ('ja', 'en'):
        config = native_config(language)
        document = codec.parse(raw, config)
        replacements = {unit.key:'Witness '+''.join(compiled.CONTROLS.findall(unit.source))
                        for unit in document.units}
        raw = codec.render(document, replacements, config)
    return sha256(raw).hexdigest()


class DirectTurn:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    def __init__(self):
        self.base = compiled.MGScriptCompiled()

    def validate_config(self, config):
        if (set(config)!={'app','script','language'} or
                (config['app'],config['script'])!=(APP,MEMBER) or
                config['language'] not in ('ja','en')):
            raise FormatError('config','Select the qualified Higurashi Ch.5 turn')

    def _parse(self, raw, config):
        self.validate_config(config)
        native = self.base.parse(raw, native_config(config['language']))
        if canonical_script(raw, self.base)!=FINGERPRINT or any(unit.speaker for unit in native.units):
            raise FormatError('edition','Higurashi Ch.5 turn source identity differs')
        shown = replace(native, format_id=FORMAT, units=tuple(
            replace(unit, speaker=LABELS[unit.key]) if unit.key in LABELS else unit
            for unit in native.units
        ))
        return native, shown

    def parse(self, raw, config):
        return self._parse(raw, config)[1]

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot','Expected the Higurashi chapter dialogue snapshot')
        native, shown = self._parse(document.raw, config)
        if shown != document or shown.state != document.state:
            raise FormatError('snapshot','Higurashi chapter speaker view changed')
        return self.base.render(native, translations, native_config(config['language']))


def setup(context):
    context.register_format(DirectTurn())
