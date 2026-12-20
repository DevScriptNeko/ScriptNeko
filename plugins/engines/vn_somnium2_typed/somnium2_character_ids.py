# SPDX-License-Identifier: GPL-3.0-only
"""Exact localized nirvanA CharacterId display dictionaries."""
from hashlib import sha256
import re

from . import binary
from .somnium2_literal_map import Somnium2LiteralMap, State
from .text_controls import literal
from scriptneko.sdk import Document, FormatError, Unit

ID = "vn_somnium2_typed:somnium2-character-ids"
VARIANT = "somnium2-character-display-names-v1"
KEY = re.compile(r"character_[0-9]{3}")


class CharacterIds(Somnium2LiteralMap):
    format_id = ID

    @staticmethod
    def validate_config(config):
        if dict(config) != {"variant": VARIANT}:
            raise FormatError("config", "Select the exact nirvanA CharacterId display variant")

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            inner = binary.unpack(raw)
            rows = binary.read_map(inner)
        except (binary.Refused, UnicodeError) as error:
            raise FormatError("format", "Unsupported native CharacterId dictionary") from error
        if len(rows) != 319 or any(not KEY.fullmatch(key) or not literal(value) for key, value, _, _ in rows):
            raise FormatError("format", "The exact authored CharacterId row layout differs")
        units, entries = [], []
        for key, label, _, _ in rows:
            unit = "entry-" + sha256(key.encode("ascii")).hexdigest()
            units.append(Unit(unit, label, order=len(units)))
            entries.append((unit, key))
        return Document(self.format_id, raw, tuple(units), State(inner, tuple(entries)))

