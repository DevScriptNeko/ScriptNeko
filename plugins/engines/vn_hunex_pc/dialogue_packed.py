# SPDX-License-Identifier: GPL-3.0-only
"""HuneX PC story dialogue with literal packed source speaker labels."""
from dataclasses import replace

from .dialogue import BASE, SPEAKER, U16, HeseDialogue, literal, split


ID = "vn_hunex_pc:hese-dialogue-packed-speakers"


def packed_speakers(document):
    """Match the exact packed SPEAKER glyph field to its following MESSAGE."""
    _, native, bank = split(document.raw)
    spans, branches = document.state
    targets = {target for _, target in branches}
    recovered = {}
    previous_end = BASE
    for span in spans:
        message = span.start - 12
        lower = max(previous_end, message - len(SPEAKER) - 240)
        previous_end = span.end
        command = native.rfind(SPEAKER, lower, message)
        if command < lower or command % 4:
            continue
        first = command + len(SPEAKER)
        payload = native[first:message]
        if len(payload) < 4 or len(payload) % 4:
            continue
        if any(position in targets for position in range(first, message, 4)):
            continue
        words = tuple(word for word, in U16.iter_unpack(payload))
        if not all(0x8000 <= word < 0x8000 + len(bank) for word in words):
            continue
        label = "".join(bank[word - 0x8000] for word in words).strip()
        if literal(label):
            recovered.update((key, label) for key, _, _ in span.spans)
    return recovered


class HesePackedSpeakerDialogue(HeseDialogue):
    format_id = ID

    def parse(self, raw, config):
        document = super().parse(raw, config)
        recovered = packed_speakers(document)
        units = tuple(
            replace(unit, speaker=recovered[unit.key])
            if unit.speaker is None and unit.key in recovered else unit
            for unit in document.units
        )
        return replace(document, format_id=self.format_id, units=units)

