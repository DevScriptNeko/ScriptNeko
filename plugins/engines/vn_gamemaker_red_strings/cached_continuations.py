# SPDX-License-Identifier: GPL-3.0-only
"""Preserve a proved cached nameplate assignment over page breaks."""

from dataclasses import replace
import unicodedata

from .native_dialogue_choices import CachedDialogueChoices, loader_view
from .preformat_literals import RESERVED, TOKEN


class CachedNameContinuations(CachedDialogueChoices):
    format_id = "vn_gamemaker_red_strings:cached-name-continuations"

    def parse(self, raw, config):
        document = super().parse(raw, config)
        native, offsets = loader_view(document.state.text, False)
        tags = iter(
            (offsets[token.end() - 1] + 1, token.group())
            for token in TOKEN.finditer(native)
            if token.group().startswith("[")
        )
        event = next(tags, None)
        name = None
        continued = False
        units = []
        for unit, spans in zip(document.units, document.state.groups, strict=True):
            while event is not None and event[0] <= spans[0][0]:
                token = event[1]
                if token.startswith("[NAME:"):
                    value = token[6:-1]
                    name = value if (
                        0 < len(value) <= 256
                        and all(c not in RESERVED and not unicodedata.category(c).startswith("C") for c in value)
                    ) else None
                    continued = False
                elif token in ("[CONTINUE]", "[CLEAR]"):
                    continued = True
                elif continued or token.partition(":")[0] not in (
                    "[PIC", "[ID", "[MARKER_COLOR", "[SFX_PITCH"
                ):
                    # Includes SETMARKER: a jump can enter after the prior NAME.
                    name = None
                    continued = False
                event = next(tags, None)
            if name and continued and unit.speaker is None and not unit.key.startswith("choice-"):
                unit = replace(unit, speaker=name)
            units.append(unit)
        return replace(document, units=tuple(units))
