# SPDX-License-Identifier: GPL-3.0-only
"""Project source character aliases onto existing MUSICUS! message edges."""
from collections.abc import Mapping
from dataclasses import replace
import re

from .sce import CONFIG, MusicusSce, fail


FORMAT = "vn_yox_plain:musicus-sce-character-symbols"
VARIANT = "advppp-musicus-sce-v16-cp932-character-symbols-v1"
CHARACTER = re.compile(r"[A-Z]{3}(?:/[A-Z]{3})?")


class MusicusCastSce(MusicusSce):
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        _aliases(config)

    def parse(self, raw, config):
        aliases = _aliases(config)
        original = MusicusSce().parse(raw, CONFIG)
        units = tuple(replace(unit, speaker=aliases[unit.speaker[-2:]])
                      if unit.speaker is not None else unit for unit in original.units)
        return replace(original, format_id=FORMAT, units=units)


def _aliases(config):
    if not isinstance(config, Mapping) or set(config) != {"variant", "character_aliases"}:
        fail("config", "Select the exact native MUSICUS! character alias mapping")
    aliases = config["character_aliases"]
    if (config["variant"] != VARIANT or not isinstance(aliases, Mapping)
            or set(aliases) != {f"{group:02d}" for group in range(31)}
            or any(type(name) is not str or CHARACTER.fullmatch(name) is None for name in aliases.values())
            or len(set(aliases.values())) != 31):
        fail("config", "Invalid native MUSICUS! character alias mapping")
    return dict(aliases)
