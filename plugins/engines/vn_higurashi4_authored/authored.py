# SPDX-License-Identifier: GPL-3.0-only
"""Attach verified native author comments to stock Chapter 4 bonus dialogue."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError
from plugins.vn_mgscript import compiled

from .witness import BOUND_SHA, LABELS

ID = "vn_higurashi4_authored:bonus-dialogue"


def canonical_script(raw):
    # The old writer does the original offset relocation. This fingerprint is
    # invariant under any supported edit in either language slot.
    for language in ("ja", "en"):
        config = {
            "variant": compiled.VARIANT,
            "language": language,
            "contract": "526490",
        }
        adapter = compiled.MGScriptCompiled()
        doc = adapter.parse(raw, config)
        replacements = {
            unit.key: "Witness " + "".join(compiled.CONTROLS.findall(unit.source))
            for unit in doc.units
        }
        raw = adapter.render(doc, replacements, config)
    return sha256(raw).hexdigest()


class AuthoredSpeakers:
    api_version = 1
    version = "1.0.0"
    format_id = ID

    def __init__(self):
        self.base = compiled.MGScriptCompiled()

    def validate_config(self, config):
        self.base.validate_config(config)
        if config["contract"] != "526490":
            raise FormatError("config", "Select the qualified Chapter 4 bonus script")

    def _parse(self, raw, config):
        self.validate_config(config)
        doc = self.base.parse(raw, config)
        if canonical_script(raw) != BOUND_SHA or any(u.speaker for u in doc.units):
            raise FormatError(
                "edition", "Chapter 4 bonus dialogue source identity differs"
            )
        return doc

    @staticmethod
    def _project(doc):
        return replace(
            doc,
            format_id=ID,
            units=tuple(
                replace(u, speaker=LABELS[u.key]) if u.key in LABELS else u
                for u in doc.units
            ),
        )

    def parse(self, raw, config):
        return self._project(self._parse(raw, config))

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError(
                "snapshot", "Expected the original Chapter 4 dialogue document"
            )
        native = self._parse(document.raw, config)
        shown = self._project(native)
        if shown != document or shown.state != document.state:
            raise FormatError("snapshot", "Chapter 4 bonus dialogue snapshot changed")
        return self.base.render(native, translations, config)
