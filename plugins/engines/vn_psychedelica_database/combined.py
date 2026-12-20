# SPDX-License-Identifier: GPL-3.0-only
"""Installed database system and fixed-row display fields as one host source."""
from collections.abc import Mapping

from scriptneko.sdk import Document, FormatError

from .codec import SystemText
from .display import DisplayText


class DatabaseText:
    api_version = 1
    version = '1.0.0'

    def __init__(self, engine_version: int):
        self.system = SystemText(engine_version)
        self.display = DisplayText(engine_version)
        self.format_id = f'vn_psychedelica_database:qualified-text-v{engine_version}'
        self.config = {'variant': f'psychedelica-database-v{engine_version}-qualified-text-v1'}

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.config:
            raise FormatError('config', 'Select installed qualified database variant')

    def parse(self, raw, config):
        self.validate_config(config)
        a = self.system.parse(raw, self.system.config)
        b = self.display.parse(raw, self.display.config)
        return Document(self.format_id, raw, a.units + b.units, (a.state, b.state))

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(replacements, Mapping):
            raise FormatError('contract', 'Expected database document and replacement map')
        baseline = self.parse(document.raw, config)
        if document != baseline or set(replacements) - {u.key for u in baseline.units}:
            raise FormatError('snapshot', 'Database snapshot or unit key differs')
        a = self.system.parse(document.raw, self.system.config)
        first = self.system.render(a, {k: v for k, v in replacements.items() if k.startswith('system-')}, self.system.config)
        b = self.display.parse(first, self.display.config)
        result = self.display.render(b, {k: v for k, v in replacements.items() if k.startswith('display-')}, self.display.config)
        fresh = self.parse(result, config)
        if [(u.key, u.source) for u in fresh.units] != [(u.key, replacements.get(u.key, u.source)) for u in baseline.units]:
            raise FormatError('verify', 'Fresh database readback differs')
        return result
