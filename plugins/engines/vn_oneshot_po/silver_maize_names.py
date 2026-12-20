# SPDX-License-Identifier: GPL-3.0-only
"""Source-confirmed OneShot labels for two exact portrait families."""

from dataclasses import replace

from .speaker_names import EnglishNamedSpeakers


ID = 'vn_oneshot_po:english-verified-silver-maize'

# The exact installed portraits used by editable units. The native source
# witnesses are a self-introduction and an independently named scene event.
LABELS = {
    'maize': 'Maize',
    'maize_smile1': 'Maize',
    'maize_smile2': 'Maize',
    'maize_strain': 'Maize',
    'maize_stress': 'Maize',
    'maize_thisisfine': 'Maize',
    'silver': 'Silver',
    'silver2': 'Silver',
    'silver3': 'Silver',
    'silver_eyeclosed': 'Silver',
    'silver_getout': 'Silver',
    'silver_lookup': 'Silver',
    'silver_rip': 'Silver',
    'silver_rip0': 'Silver',
    'silver_rip2': 'Silver',
    'silver_square1': 'Silver',
    'silver_square2': 'Silver',
    'silver_worry': 'Silver',
}


class EnglishSilverMaizeSpeakers(EnglishNamedSpeakers):
    format_id = ID

    def _with_names(self, document):
        baseline = super()._with_names(document)
        units = []
        for unit in baseline.units:
            self.base.cancellation.check()
            label = LABELS.get(unit.speaker.casefold()) if unit.speaker else None
            units.append(replace(unit, speaker=label) if label else unit)
        return replace(baseline, format_id=self.format_id, units=tuple(units))
