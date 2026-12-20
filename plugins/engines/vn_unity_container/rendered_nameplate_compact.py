# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError

from .investigations_compact_text import InvestigationsCompactText
from .rendered_nameplate_text import ExactRenderedNameplates, NATIVE_CONFIG, object_name, structure_pin


class NativeProjection(ExactRenderedNameplates):
    def validate_config(self, config):
        if dict(config) != NATIVE_CONFIG:
            raise FormatError('config', 'Select exact English GK2 native messages')


class CompactRenderedNameplates(InvestigationsCompactText):
    format_id = 'vn_unity_container:investigations-compact-exact-rendered-nameplates'

    def __init__(self):
        self.inner = NativeProjection()


STOCK = "e73a7cefdff9278fd0ccbddb26075f6065f6dc14d5d47d48bdbeda6035ed0bf0"
SHAPE = "127f42e6027c90ffb3063f76a484f23455a552dd5bf1bc4f346654b70756e23d"
FIELDS = frozenset(("record-00000-part-0050", "record-00000-part-0051"))


class EdgeworthProjection(ExactRenderedNameplates):
    format_id = "vn_unity_container:investigations-gk2-edgeworth-exact-window"

    def validate_config(self, config):
        if dict(config) != NATIVE_CONFIG:
            raise FormatError("config", "Select exact English GK2 native messages")

    def parse(self, raw, config):
        self.validate_config(config)
        document = self.native.parse(raw, NATIVE_CONFIG)
        if object_name(raw) != "sce0_c1_0b" or (sha256(raw).hexdigest() != STOCK and structure_pin(self.native, document) != SHAPE):
            raise FormatError("edition", "The source differs from the witnessed Edgeworth native message object")
        if not FIELDS <= {unit.key for unit in document.units}:
            raise FormatError("edition", "The witnessed Edgeworth fields are missing")
        units = tuple(replace(unit, speaker="Edgeworth") if unit.key in FIELDS else unit for unit in document.units)
        return Document(self.format_id, raw, units, document)


class CompactEdgeworthProjection(InvestigationsCompactText):
    format_id = "vn_unity_container:investigations-compact-gk2-edgeworth-exact-window"

    def __init__(self):
        self.inner = EdgeworthProjection()

    @staticmethod
    def config(config):
        safe = InvestigationsCompactText.config(config)
        if safe["game"] != "gk2":
            raise FormatError("config", "Select the exact GK2 English compact message variant")
        return safe
