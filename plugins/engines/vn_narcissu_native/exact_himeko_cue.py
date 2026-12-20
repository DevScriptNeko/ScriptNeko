# SPDX-License-Identifier: GPL-3.0-only
"""Expose only the stock cue explicitly tied to Natsumi Yanase in the script."""

from dataclasses import replace

from .onnanoko import AuthoredQuoteOnnaNoKo
from scriptneko.sdk import FormatError

FORMAT = 'vn_narcissu_native:authored-quote-voice-roles-and-exact-himeko-cue'
CAST = {'en':'Himeko Shinohara','ja':'篠原姫子'}
SPANS = {'en':frozenset(('line-46684-control-0','line-46684-control-1')),
         'ja':frozenset(('line-10207-control-1',))}


class ExactHimekoCue:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def __init__(self):
        self.previous = AuthoredQuoteOnnaNoKo()

    def parse(self, raw, configuration):
        document = self.previous.parse(raw,configuration)
        locale = configuration['source_locale']
        anchors = SPANS[locale]
        selected = tuple(unit for unit in document.units if unit.key in anchors)
        if len(selected)!=len(anchors) or any(unit.speaker is not None for unit in selected):
            raise FormatError('metadata','The exact Narcissu credited cue scope changed')
        return replace(document,format_id=FORMAT,units=tuple(
            replace(unit,speaker=CAST[locale]) if unit.key in anchors else unit for unit in document.units))

    def render(self, document, targets, configuration):
        if self.parse(document.raw,configuration)!=document:
            raise FormatError('snapshot','The exact Narcissu credited cue changed')
        return self.previous.render(self.previous.parse(document.raw,configuration),targets,configuration)
