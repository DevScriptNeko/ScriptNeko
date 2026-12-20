# SPDX-License-Identifier: GPL-3.0-only
"""Bind a punctuation span only to its own pinned, adjacent native label."""

from dataclasses import replace
from plugins.vn_hakuoki_fixed_controls.edo_numbered_labels import label_class
from plugins.vn_hakuoki_fixed_controls.protagonist_labels import (
    PROTAGONIST,
    NAME_OPERAND_SHA256,
)
from plugins.vn_hakuoki_fixed_controls.native_stcm import fail, INS
from .text import EdoInlineBranchText, pin, text_at
from .punctuation_map import MAP


class EdoPunctuationRoles(EdoInlineBranchText):
    format_id = "vn_hakuoki_edo_inline_branches:punctuation-roles"

    def projection(self, legacy, branch):
        units = super().projection(legacy, branch)
        original, _ = self.stock(legacy.raw)
        spans = MAP.get(pin(original))
        if not spans:
            return units
        output = []
        applied = 0
        for u in units:
            if u.key not in spans:
                output.append(u)
                continue
            setter, raw_pin, display_pin = spans[u.key]
            name = text_at(original, setter + INS.size)
            if (
                pin(name.encode()) != raw_pin
                or u.speaker
                or any(c.isalnum() for c in u.source)
            ):
                fail(
                    "snapshot",
                    "The native label does not match the admitted punctuation span",
                )
            if raw_pin == NAME_OPERAND_SHA256:
                display = PROTAGONIST
            else:
                explicit = label_class(name)
                if explicit is None:
                    fail("snapshot", "Missing exact English label")
                display = explicit[1]
            if pin(display.encode()) != display_pin:
                fail("snapshot", "Unexpected native speaker")
            output.append(replace(u, speaker=display))
            applied += 1
        if applied != len(spans):
            fail("snapshot", "Missing qualified punctuation span")
        return tuple(output)
