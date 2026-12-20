# SPDX-License-Identifier: GPL-3.0-only
"""Additive v47 native text contract; legacy selection remains unchanged."""

from collections.abc import Mapping
from dataclasses import replace
import unicodedata

from scriptneko.sdk import Document, FormatError, GameAssetError
from .somnium2_literal_map import Somnium2LiteralMap
from .text_controls import PAIRS, PRINTF, literal
from .linked_text import LinkedText, BASE
from .linked_package import LinkedPackage, VARIANT as LEGACY_PACKAGE

MAP = "vn_nosleep_msgpack:controlled-map"
MAP_CONFIG = {"variant": "nosleep-v47-native-message-controls-v1"}
TEXT_CONFIG = {"variant": "nosleep-v47-controlled-actor-text-v1"}
PACKAGE_VARIANT = "nosleep-psynca-v47-controlled-linked-local-text-v1"


def tokens(value):
    """Keep markup, substitutions, escapes, PUA and controls in native order."""
    result, position = [], 0
    while position < len(value):
        char = value[position]
        if char in PAIRS:
            start, stack = position, [PAIRS[char]]
            position += 1
            while position < len(value) and stack:
                if value[position] == "\\" and position + 1 < len(value):
                    position += 2
                    continue
                if value[position] in PAIRS:
                    stack.append(PAIRS[value[position]])
                elif value[position] == stack[-1]:
                    stack.pop()
                position += 1
            result.append(value[start:position])
            continue
        if char == "\\":
            result.append(value[position : position + 2])
            position += min(2, len(value) - position)
            continue
        if char == "%":
            token = PRINTF.match(value, position)
            end = token.end() if token else position + 1
            result.append(value[position:end])
            position = end
            continue
        if (
            char in "]}>"
            or char in "$@#|^_"
            or unicodedata.category(char) in ("Cc", "Cf", "Co")
        ):
            result.append(char)
        position += 1
    return tuple(result)


class NoSleepControlledMap(Somnium2LiteralMap):
    format_id = MAP

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != MAP_CONFIG:
            raise FormatError(
                "config", "Select exact No Sleep v47 native message controls"
            )

    def parse(self, raw, config):
        return replace(super().parse(raw, config), format_id=self.format_id)

    def render(self, document, replacements, config):
        if (
            type(document) is not Document
            or type(replacements) is not dict
            or len(replacements) > 10000
        ):
            raise FormatError("mapping", "Expected a bounded exact target map")
        source = self.parse(document.raw, config)
        known = {unit.key: unit.source for unit in source.units}
        for key, target in replacements.items():
            if (
                key not in known
                or not literal(target)
                or tokens(target) != tokens(known[key])
            ):
                raise FormatError(
                    "controls",
                    "Preserve ordered native controls and private-use glyphs",
                )
        return super().render(document, replacements, config)


class NativeMap:
    def __init__(self):
        self.map = NoSleepControlledMap()

    def parse(self, raw, config):
        if dict(config) != BASE:
            raise FormatError("config", "Select the exact No Sleep base projection")
        return self.map.parse(raw, MAP_CONFIG)

    def render(self, document, replacements, config):
        if dict(config) != BASE:
            raise FormatError("config", "Select the exact No Sleep base projection")
        return self.map.render(document, replacements, MAP_CONFIG)


class NoSleepControlledText(LinkedText):
    format_id = "vn_nosleep_msgpack:controlled-linked-text"

    def __init__(self):
        self.base = NativeMap()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != TEXT_CONFIG:
            raise FormatError(
                "config", "Select the exact controlled No Sleep actor projection"
            )


class NoSleepControlledPackage(LinkedPackage):
    codec_id = "vn_nosleep_msgpack:controlled-native-actors"
    text_config = TEXT_CONFIG

    def __init__(self, check=lambda: None):
        super().__init__(check)
        self.format = NoSleepControlledText()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or config.get("variant") != PACKAGE_VARIANT:
            raise GameAssetError("config", "Select the controlled No Sleep v47 package")
        LinkedPackage.validate_config(dict(config, variant=LEGACY_PACKAGE))

    def snapshot(self, sources, config, context):
        index, data, projected = super().snapshot(sources, config, context)
        return replace(index, codec_id=self.codec_id), data, projected
