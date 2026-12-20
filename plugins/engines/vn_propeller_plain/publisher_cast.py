# SPDX-License-Identifier: GPL-3.0-only
"""Exact publisher-named Tokyo Babel voice groups for the separate cast profile."""
from collections.abc import Mapping
from dataclasses import replace

from .msc import CONFIG_SPLIT_VOICE, TokyoBabelMscMultipartVoice, fail


CONFIG = {"variant": "propeller-msc-v1-tokyo-babel-en-publisher-voice-groups"}
PUBLISHER_CAST = {
    "BER": "Belial",
    "DAM": "Dantalion",
    "GET": "Gether",
    "HAG": "Oshiba Hagane",
    "KAM": "Camael",
    "KER": "Cerberus",
    "LUC": "Lucifuge Rofocale",
    "MES": "Messenger",
    "MIY": "Kurou Miyako",
    "RIV": "Leviathan",
    "ULI": "Uriel",
}
DISPLAY_NAMES = {f"Voice {code}": name for code, name in PUBLISHER_CAST.items()}
NATIVE = TokyoBabelMscMultipartVoice()


class TokyoBabelMscPublisherCast(TokyoBabelMscMultipartVoice):
    format_id = "vn_propeller_plain:msc-publisher-cast"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail("config", "Select the exact Tokyo Babel publisher voice group representation")

    def parse(self, raw, config):
        self.validate_config(config)
        native = NATIVE.parse(raw, CONFIG_SPLIT_VOICE)
        units = tuple(
            replace(unit, speaker=DISPLAY_NAMES[unit.speaker]) if unit.speaker in DISPLAY_NAMES else unit
            for unit in native.units
        )
        return replace(native, format_id=self.format_id, units=units)
