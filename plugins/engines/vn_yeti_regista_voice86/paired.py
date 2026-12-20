# SPDX-License-Identifier: GPL-3.0-only
"""Bind a display fragment to the explicit log name of the same local cue."""
from dataclasses import replace
from scriptneko.sdk import FormatError
from . import display
from .paired_offsets import LINKS

PROFILE = ("profile_root_double_native:windows-steam-438130-en-paired-display-and-static-art", "1.7.0")
TEXT = "vn_yeti_regista_voice86:root-double-paired-text"


def paired(document):
    plan = display.identify(document.raw)
    rows = {u.key: u for u in document.units}
    # DisplayScene has already verified the scene fingerprint with only
    # mutable text pointers masked. Never reuse a cue across scenes.
    for key, other in LINKS.get(plan[2] if plan else None, {}).items():
        line, logged = rows.get(key), rows.get(other)
        if not line or line.speaker or not logged or not logged.speaker:
            raise FormatError("actor", "Unexpected Root Double display pair")
        rows[key] = replace(line, speaker=logged.speaker)
    return replace(document, format_id=TEXT, units=tuple(rows.values()))


class PairedScene(display.DisplayScene):
    format_id = TEXT

    def parse(self, raw, value):
        return paired(super().parse(raw, value))

    def render(self, document, translations, value):
        if type(document) is not display.Document:
            raise FormatError("snapshot", "Expected an original Root Double scene")
        original = super().parse(document.raw, value)
        if document != paired(original) or document.state != original.state:
            raise FormatError("snapshot", "Changed display scene or actor")
        return display.DisplayScene().render(original, translations, value)
