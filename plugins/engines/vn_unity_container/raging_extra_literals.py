# SPDX-License-Identifier: GPL-3.0-only
"""Preserve unframed strings at four verified structural positions.
These rows have no direct speaker label. Editing does not add a message
frame or infer whether the original engine ever displays them.
"""

from dataclasses import replace
from scriptneko.sdk import Document, FormatError, Unit
from .raging_styled_combined import RagingLoopStyledMessagesAndChoices, CONFIG_VARIANT
from .raging_projected_base import decode, encode, literal, MAX_TARGET, PADDING
from .freeze import mapping as capture

ID = "vn_unity_container:raging-loop-extra-literals"
VARIANT = "raging-loop-steam-648100-build-4422698-additional-literals-v1"
# Physical line addresses are stable because the base writer disallows
# newline injection. Positions are zero based. No literal values are stored.
LAYOUT = {
    ("chart_unlock", "en"): (356, 4, 4, "#MesSta", "#MesName"),
    ("test", "en"): (1392, 1008, 1009, "#data", "#MesEnd"),
    ("test", "ja"): (1392, 1008, 1009, "#data", "#MesEnd"),
    ("scenario02_victim", "ja"): (15822, 14740, 14742, "#MesEnd", "#MesEnd"),
    ("scenario07_last", "ja"): (44360, 27571, 27571, "#MesEnd", "#Se"),
}


def require(ok):
    if not ok:
        raise FormatError(
            "layout", "Unsupported extra literal position, marker or script shape"
        )


def location(text, name, locale):
    shape = LAYOUT.get((name, locale))
    require(shape is not None)
    count, a, b, left, right = shape
    lines = text.split("\n")
    require(
        len(lines) == count
        and lines[a - 1].partition("(")[0] == left
        and lines[b + 1].partition("(")[0] == right
    )
    return lines, range(a, b + 1)


def validate(value):
    require(
        type(value) is str
        and 0 < len(value) <= MAX_TARGET
        and literal(value)
        and "@n" not in value
        and value == value.strip(PADDING)
    )


class AdditionalLiterals:
    api_version = 1
    version = "1.0.0"
    format_id = ID

    def __init__(self):
        self.base = RagingLoopStyledMessagesAndChoices()

    @staticmethod
    def validate_config(config):
        require(
            config
            in (
                {"variant": VARIANT, "locale": "ja"},
                {"variant": VARIANT, "locale": "en"},
            )
        )

    def parse(self, raw, config):
        self.validate_config(config)
        locale = config["locale"]
        name, _, _, text = decode(raw)
        lines, rows = location(text, name, locale)
        baseline = self.base.parse(raw, {"variant": CONFIG_VARIANT, "locale": locale})
        require(
            not any(span.line - 1 in rows for span in baseline.state[0].state.spans)
        )
        units = list(baseline.units)
        for i in rows:
            value = lines[i].removesuffix("\r")
            validate(value)
            units.append(
                Unit(key=f"extra-{i + 1}-literal", source=value, order=len(units))
            )
        ordered = sorted(
            units,
            key=lambda u: int(
                u.key.split("-")[2 if u.key.startswith("message-") else 1]
            ),
        )
        return Document(
            ID, raw, tuple(replace(u, order=i) for i, u in enumerate(ordered)), baseline
        )

    def render(self, document, translations, config):
        require(type(document) is Document)
        checked = self.parse(document.raw, config)
        require(checked == document)
        try:
            targets = capture(translations, 150000)
        except ValueError as exc:
            raise FormatError(
                "mapping", "Invalid extra-literal translation mapping"
            ) from exc
        require(set(targets) <= {u.key for u in checked.units})
        ordinary = {k: v for k, v in targets.items() if not k.startswith("extra-")}
        locale = config["locale"]
        raw = (
            self.base.render(
                checked.state, ordinary, {"variant": CONFIG_VARIANT, "locale": locale}
            )
            if ordinary
            else checked.raw
        )
        name, prefix, bom, text = decode(raw)
        lines, rows = location(text, name, locale)
        for i in rows:
            key = f"extra-{i + 1}-literal"
            if key in targets:
                validate(targets[key])
                lines[i] = targets[key] + ("\r" if lines[i].endswith("\r") else "")
        raw = encode(prefix, bom, "\n".join(lines))
        after = self.parse(raw, config)
        require(
            [(u.key, u.speaker, u.source) for u in after.units]
            == [(u.key, u.speaker, targets.get(u.key, u.source)) for u in checked.units]
        )
        return raw
