# SPDX-License-Identifier: GPL-3.0-only
"""Use verified stock authoring evidence for Higurashi Ch.5–8 speaker display."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from plugins.vn_mgscript.compiled import CONTROLS, MGScriptCompiled, VARIANT
from scriptneko.sdk import Document, FormatError


FORMAT = 'vn_higurashi_stock_source_turns:compiled-bilingual-attribution'
LOCALES = ('ja', 'en')


def native_config(app, language):
    return {'variant': VARIANT, 'contract': app, 'language': language}


def canonical_script(codec, raw, app):
    for language in LOCALES:
        config = native_config(app, language)
        document = codec.parse(raw, config)
        neutral = {
            unit.key: 'Witness ' + ''.join(CONTROLS.findall(unit.source))
            for unit in document.units
        }
        raw = codec.render(document, neutral, config)
    return sha256(raw).hexdigest()


class StockAuthoredTurns:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def __init__(self, witnesses):
        self.witnesses = witnesses
        self.base = MGScriptCompiled()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or config.keys() != {'app', 'script', 'language'}
                or not all(type(value) is str for value in config.values())
                or config['language'] not in LOCALES
                or (config['app'], config['script']) not in self.witnesses):
            raise FormatError('config', 'Select a verified Higurashi stock attribution carrier')

    def _parse(self, raw, config):
        self.validate_config(config)
        app, language = config['app'], config['language']
        identity, locale_labels = self.witnesses[app, config['script']]
        native = self.base.parse(raw, native_config(app, language))
        names = locale_labels[language]
        if (canonical_script(self.base, raw, app) != identity or any(unit.speaker for unit in native.units)
                or not names.keys() <= {unit.key for unit in native.units}):
            raise FormatError('edition', 'Compiled script differs from the verified Higurashi stock witness')
        shown = replace(native, format_id=FORMAT, units=tuple(
            replace(unit, speaker=names[unit.key]) if unit.key in names else unit
            for unit in native.units))
        return native, shown

    def parse(self, raw, config):
        return self._parse(raw, config)[1]

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot', 'Expected the original Higurashi labelled document')
        native, shown = self._parse(document.raw, config)
        if shown != document or shown.state != document.state:
            raise FormatError('snapshot', 'Higurashi stock speaker view changed')
        return self.base.render(native, translations, native_config(config['app'], config['language']))
