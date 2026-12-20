# SPDX-License-Identifier: GPL-3.0-only
"""Display the source-proven speaker of a specific native continuation."""

from collections.abc import Mapping
from dataclasses import replace

from .character_names import CharacterNamedRpyc
from scriptneko.sdk import Document, FormatError


class CinderellaContinuations:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_renpy_container:cinderella-source-continuations'

    def __init__(self):
        self.parent = CharacterNamedRpyc()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or set(config) != {'native', 'links'}:
            raise FormatError('config', 'Expected a parent codec configuration and exact continuation links')
        self.parent.validate_config(config['native'])
        links = config['links']
        if (not isinstance(links, Mapping) or not 1 <= len(links) <= 2
                or any(type(a) is not str or type(b) is not str or not 1 <= len(a) <= 100
                       or not 1 <= len(b) <= 100 or a == b or b in links for a, b in links.items())):
            raise FormatError('config', 'Expected one or two distinct native continuation and predecessor keys')

    def _parse(self, raw, config):
        self.validate_config(config)
        parent = self.parent.parse(raw, config['native'])
        links = dict(config['links'])
        by_key = {unit.key: unit for unit in parent.units}
        for key, prev in links.items():
            target, predecessor = by_key.get(key), by_key.get(prev)
            if (target is None or target.speaker != 'extend' or predecessor is None
                    or predecessor.speaker in (None, 'extend') or predecessor.order >= target.order):
                raise FormatError('snapshot', 'Continuation or its authored predecessor differs from the recipe')
        units = tuple(replace(unit, speaker=by_key[links[unit.key]].speaker)
                      if unit.key in links else unit for unit in parent.units)
        candidate = Document(self.format_id, raw, units, (parent.state, tuple(sorted(links.items()))),
                             parent.diagnostics)
        return candidate, parent

    def parse(self, raw, config):
        return self._parse(raw, config)[0]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError('snapshot', 'Expected the source continuation document')
        expected, parent = self._parse(document.raw, config)
        if expected != document:
            raise FormatError('snapshot', 'Continuation document changed')
        return self.parent.render(parent, translations, config['native'])
