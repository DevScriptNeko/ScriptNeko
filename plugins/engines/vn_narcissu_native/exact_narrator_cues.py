# SPDX-License-Identifier: GPL-3.0-only
"""Detached three-cue projection backed by explicit native narration."""

from dataclasses import replace

from ._caret import _VOICE
from .bilingual_actor_cues import ExactBilingualCues
from scriptneko.sdk import FormatError


FORMAT = "vn_narcissu_native:authored-narrator-three-bilingual-voice-cues"
SPEAKER = {"en": "Himeko Shinohara", "ja": "篠原姫子"}
# Unit key, active native cue line, and exact shared recording stem.
CUES = {
    "en": (("line-47488-control-0", 47486, "0114"),
           ("line-58905-control-0", 58903, "0375"),
           ("line-63589-control-0", 63587, "0463")),
    "ja": (("line-10814-control-1", 10813, "0114"),
           ("line-19238-control-1", 19237, "0375"),
           ("line-22667-control-1", 22666, "0463")),
}


class ExactNarratorCues:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    def __init__(self):
        self.previous = ExactBilingualCues()

    def parse(self, raw, configuration):
        document = self.previous.parse(raw, configuration)
        locale = configuration["source_locale"]
        rows = CUES[locale]
        selected = {key for key, _, _ in rows}
        targets = {unit.key: unit for unit in document.units if unit.key in selected}
        if targets.keys() != selected or any(unit.speaker is not None for unit in targets.values()):
            raise FormatError("metadata", "Exact Narcissu narrator-attributed quote scope changed")
        lines = raw.decode("utf-8-sig").splitlines()
        for key, command, suffix in rows:
            target_line = int(key.split("-", 2)[1])
            line = lines[command - 1]
            cue = f'w2/1/hime1_{suffix}.ogg'
            if not _VOICE.fullmatch(line) or line.split('"')[1].replace("\\", "/").casefold() != cue:
                raise FormatError("metadata", "Exact Narcissu native recording cue changed", key)
            if any(row.strip() and not row.lstrip().startswith(";") for row in lines[command:target_line - 1]):
                raise FormatError("metadata", "Unexpected executable row before the qualified Narcissu quote", key)
        return replace(document, format_id=FORMAT, units=tuple(
            replace(unit, speaker=SPEAKER[locale]) if unit.key in selected else unit for unit in document.units))

    def render(self, document, targets, configuration):
        if self.parse(document.raw, configuration) != document:
            raise FormatError("snapshot", "The exact narrator-attributed Narcissu quotes changed")
        baseline = self.previous.parse(document.raw, configuration)
        return self.previous.render(baseline, targets, configuration)
