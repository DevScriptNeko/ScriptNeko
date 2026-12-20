# SPDX-License-Identifier: GPL-3.0-only
"""Add an exact native protagonist identity to the reviewed English scripts."""
from dataclasses import replace
from hashlib import sha256
from struct import iter_unpack

from .edo_display_labels import EdoDisplayLabels, BASE, literal_wrapper_roles
from .kyoto_source_labels import KyotoSourceLabels
from .native_stcm import instructions, literal_argument


PROTAGONIST = "Chizuru Yukimura"
NAME_OPERAND_SHA256 = "80b429fddf358c3ef39f391b33f2177615f11641f8309ee55d85e266417a1258"


def protagonist_offsets(source):
    rows = instructions(source)
    roles = literal_wrapper_roles(source, rows)
    offsets = {row.offset for row in rows}
    competing_entries = {word for word, in iter_unpack("<I", source[:len(source) & ~3]) if word in offsets}
    matched = set()
    for setter, message in zip(rows, rows[1:]):
        if (not setter.call or not message.call or roles.get(setter.opcode) != 201
                or roles.get(message.opcode) != 101 or setter.end != message.offset
                or message.offset in competing_entries or literal_argument(source, message) is None):
            continue
        name = literal_argument(source, setter)
        if name and name.startswith("#Name[1] ") and sha256(name.encode()).hexdigest() == NAME_OPERAND_SHA256:
            matched.add(message.offset)
    return matched


class ProtagonistProjection:
    def parse(self, raw, config):
        document = super().parse(raw, config)
        if config.get("speaker_scope") == "omit":
            return replace(document, format_id=self.format_id)
        source = raw if sha256(raw).hexdigest() in self.source_pins else self.canonical_source(raw, self.base.parse(raw, BASE))
        proven_offsets = protagonist_offsets(source)
        units = tuple(
            replace(unit, speaker=PROTAGONIST) if unit.speaker is None and int(unit.key.split("-")[1]) in proven_offsets
            else unit for unit in document.units
        )
        return replace(document, format_id=self.format_id, units=units)


class EdoProtagonistLabels(ProtagonistProjection, EdoDisplayLabels):
    format_id = "vn_hakuoki_fixed_controls:edo-protagonist-labels"
    version = "1.0.0"


class KyotoProtagonistLabels(ProtagonistProjection, KyotoSourceLabels):
    format_id = "vn_hakuoki_fixed_controls:kyoto-protagonist-source-labels"
    version = "1.0.0"
