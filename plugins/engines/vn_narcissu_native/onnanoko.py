# SPDX-License-Identifier: GPL-3.0-only
"""Add one creator-credited character role to the existing exact script projection."""

from dataclasses import replace

from scriptneko.sdk import FormatError
from .authored_voices import AuthoredQuoteVoiceRoles
from .onnanoko_units import APPROVED_UNITS


FORMAT = 'vn_narcissu_native:authored-quote-voice-roles-onnanoko'
ROLE_NAMES = {'en': 'Onna no ko (little girl)', 'ja': '女の子'}


class AuthoredQuoteOnnaNoKo:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def __init__(self):
        self.legacy = AuthoredQuoteVoiceRoles()

    def parse(self, raw, config):
        baseline = self.legacy.parse(raw, config)
        locale = config['source_locale']
        keys = APPROVED_UNITS[locale]
        matched = set()
        units = []
        # The base parser qualifies the unchanged native control skeleton,
        # including the active cue operands, before this exact unit set applies.
        for unit in baseline.units:
            if unit.key in keys:
                if unit.speaker is not None or unit.key in matched:
                    raise FormatError('metadata', 'Narcissu Onna no ko scope overlaps an existing role')
                matched.add(unit.key)
                unit = replace(unit, speaker=ROLE_NAMES[locale])
            units.append(unit)
        if matched != keys:
            raise FormatError('metadata', 'Narcissu qualified Onna no ko units are missing')
        return replace(baseline, format_id=FORMAT, units=tuple(units))

    def render(self, document, translations, config):
        if self.parse(document.raw, config) != document:
            raise FormatError('snapshot', 'Narcissu verified character projection changed')
        return self.legacy.render(self.legacy.parse(document.raw, config), translations, config)
