# SPDX-License-Identifier: GPL-3.0-only
"""English Kyoto punctuation projected only from stock adjacent labels."""

from dataclasses import replace
from hashlib import sha256
from .native_stcm import fail, INS, U32, data
from .punctuation_dialogue import EnglishStoryPunctuation
from .protagonist_labels import PROTAGONIST, NAME_OPERAND_SHA256
from .edo_numbered_labels import label_class
from .kyoto_label_map import MAP


class KyotoPunctuationLabels(EnglishStoryPunctuation):
    format_id = "vn_hakuoki_fixed_controls:kyoto-punctuation-roles"

    def validate_config(self, config):
        super().validate_config(config)
        if config["edition"] != "kyoto":
            fail("edition", "Expected the Kyoto English story")

    def parse(self, raw, config):
        document = super().parse(raw, config)
        stock, _ = self._qualified_source(raw, "kyoto")
        spans = MAP.get(sha256(stock).hexdigest())
        if not spans:
            return document
        output = []
        applied = 0
        for u in document.units:
            if u.key not in spans:
                output.append(u)
                continue
            setter, raw_pin, display_pin = spans[u.key]
            payload = data(stock, U32.unpack_from(stock, setter + INS.size)[0])
            if not payload or u.speaker or any(c.isalnum() for c in u.source):
                fail("snapshot", "Unexpected native label context")
            operand = payload.partition(b"\0")[0]
            if sha256(operand).hexdigest() != raw_pin:
                fail("snapshot", "The native role is not the selected one")
            if raw_pin == NAME_OPERAND_SHA256:
                display = PROTAGONIST
            else:
                label = label_class(operand.decode("utf-8"))
                if label is None:
                    fail("snapshot", "The roster label is not unique")
                display = label[1]
            if sha256(display.encode()).hexdigest() != display_pin:
                fail("snapshot", "Unexpected display label")
            output.append(replace(u, speaker=display))
            applied += 1
        if len(spans) != applied:
            fail("snapshot", "Missing native label")
        return replace(document, units=tuple(output))
