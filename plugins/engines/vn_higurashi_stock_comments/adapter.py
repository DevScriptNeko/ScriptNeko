# SPDX-License-Identifier: GPL-3.0-only
"""Stock source-comment speaker metadata for exact MGSC corpus variants."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError
from plugins.vn_mgscript import compiled

from .fact_table import WITNESSES

ID = "vn_higurashi_stock_comments:compiled-speakers"


def native_config(app, language):
    return {"variant": compiled.VARIANT, "language": language, "contract": app}


def canonical_script(raw, app):
    adapter = compiled.MGScriptCompiled()
    for language in ("ja", "en"):
        config = native_config(app, language)
        doc = adapter.parse(raw, config)
        replacements = {
            unit.key: "Witness " + "".join(compiled.CONTROLS.findall(unit.source))
            for unit in doc.units
        }
        raw = adapter.render(doc, replacements, config)
    return sha256(raw).hexdigest()


class StockCommentSpeakers:
    api_version, version, format_id = 1, "1.0.0", ID

    def __init__(self):
        self.base = compiled.MGScriptCompiled()

    def validate_config(self, config):
        if set(config) != {"app", "script", "language"} or config["language"] not in (
            "ja",
            "en",
        ):
            raise FormatError(
                "config", "Choose a qualified Higurashi stock label carrier"
            )
        key = (config["app"], config["script"])
        if any(type(x) is not str for x in key) or key not in WITNESSES:
            raise FormatError(
                "config", "Higurashi stock speaker source identity unavailable"
            )

    def _parse(self, raw, config):
        self.validate_config(config)
        app, script = config["app"], config["script"]
        expected, labels = WITNESSES[app, script]
        native = self.base.parse(raw, native_config(app, config["language"]))
        if canonical_script(raw, app) != expected or any(
            u.speaker for u in native.units
        ):
            raise FormatError(
                "edition", "Higurashi stock annotated compiled script differs"
            )
        shown = replace(
            native,
            format_id=ID,
            units=tuple(
                replace(unit, speaker=labels[unit.key]) if unit.key in labels else unit
                for unit in native.units
            ),
        )
        return native, shown

    def parse(self, raw, config):
        return self._parse(raw, config)[1]

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError(
                "snapshot", "Expected the original Higurashi labelled document"
            )
        native, shown = self._parse(document.raw, config)
        if shown != document or shown.state != document.state:
            raise FormatError("snapshot", "Higurashi stock speaker view changed")
        return self.base.render(
            native, translations, native_config(config["app"], config["language"])
        )
