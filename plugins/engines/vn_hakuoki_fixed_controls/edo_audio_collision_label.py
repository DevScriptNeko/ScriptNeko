# SPDX-License-Identifier: GPL-3.0-only
"""One source-authored Edo display label with an independently qualified audio cue."""

from dataclasses import replace
from hashlib import sha256

from .edo_display_labels import BASE
from .edo_numbered_labels import EdoNumberedLabels, label_class, offset
from .native_stcm import instructions, literal_argument


SOURCE_SHA256 = '55a5461546e5d6cc4dd01d6e9cff13b9ba46f6c593190e321f9ad6aad0017c0f'
NAME_CALL = 509948
MESSAGE_CALL = 510008


class EdoAudioCollisionLabel(EdoNumberedLabels):
    format_id = 'vn_hakuoki_fixed_controls:edo-audio-qualified-display-label'

    def parse(self,raw,config):
        document = super().parse(raw,config)
        if config['speaker_scope'] == 'omit' or not any(
                offset(unit) == MESSAGE_CALL and unit.speaker is None for unit in document.units):
            return document
        digest = sha256(raw).hexdigest()
        original = raw if digest in self.source_pins else self.canonical_source(raw,self.base.parse(raw,BASE))
        if sha256(original).hexdigest() != SOURCE_SHA256:
            return document
        setter, = (row for row in instructions(original) if row.offset == NAME_CALL)
        label = label_class(literal_argument(original,setter))
        if label is None or label[0] != 'fixed_control_editable_span':
            return document
        return replace(document,units=tuple(replace(unit,speaker=label[1])
                       if offset(unit) == MESSAGE_CALL and unit.speaker is None else unit for unit in document.units))
