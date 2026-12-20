# SPDX-License-Identifier: GPL-3.0-only
"""Detached, exact-window displayed name projection for four English GK2 objects."""
from dataclasses import replace
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import Document, FormatError

from .investigations_qualified_text import InvestigationsQualifiedText, VARIANT as NATIVE
from .rendered_nameplate_pins import AUTHORITY
from .snapshot import same


FORMAT = "vn_unity_container:investigations-gk2-exact-rendered-nameplates"
VARIANT = "investigations-gk2-english-exact-rendered-nameplates-v1"
CONFIG = {"variant": VARIANT}
NATIVE_CONFIG = {"variant": NATIVE, "game": "gk2"}


def object_name(raw):
    end = 4 + unpack_from("<i", raw)[0]
    return raw[4:end].decode("utf-8")


def structure_pin(codec, doc):
    normalized = codec.render(doc, {unit.key: "Q" for unit in doc.units}, NATIVE_CONFIG)
    return sha256(normalized).hexdigest()


class ExactRenderedNameplates:
    format_id, api_version, version = FORMAT, 1, "1.0.0"

    def __init__(self):
        self.native = InvestigationsQualifiedText()

    def validate_config(self, config):
        if dict(config) != CONFIG:
            raise FormatError("config", "Select the exact GK2 English rendered nameplates")

    def parse(self, raw, config):
        self.validate_config(config)
        document = self.native.parse(raw, NATIVE_CONFIG)
        proof = AUTHORITY.get(object_name(raw))
        units = document.units
        if proof is not None:
            if sha256(raw).hexdigest() != proof["stock"] and structure_pin(self.native, document) != proof["structure"]:
                raise FormatError("edition", "The witnessed message object structure differs from exact stock")
            named = set(proof["fields"])
            if not named <= {unit.key for unit in units}:
                raise FormatError("edition", "A witnessed message part is absent")
            units = tuple(replace(unit, speaker=proof["label"]) if unit.key in named else unit for unit in units)
        return Document(self.format_id, raw, units, document)

    def render(self, document, translations, config):
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            raise FormatError("snapshot", "The rendered nameplate projection differs from exact source")
        rendered = self.native.render(baseline.state, translations, NATIVE_CONFIG)
        fresh = self.parse(rendered, config)
        if [(unit.key, unit.speaker) for unit in fresh.units] != [(unit.key, unit.speaker) for unit in baseline.units]:
            raise FormatError("projection", "Native text edit changed the witnessed nameplate associations")
        return rendered
