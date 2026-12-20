# SPDX-License-Identifier: GPL-3.0-only
"""LMRR Windows English. Only an explicit edit replaces a pinned defective row."""

import csv
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import re
from scriptneko.sdk import Document, FormatError, Unit
from .freeze import mapping
from .love_money_locales import LoveMoneyLocalizedPackage, LoveMoneyLocalizedText
from .love_money_named import (
    LoveMoneyNamedPackage,
    LoveMoneyNamedText,
    checked_names,
    envelope,
    split,
)
from .love_money_ch import ChineseStoryPair
from .love_money_package import LoveMoneyPackage
from .love_money_text import (
    MAX_ROWS,
    SCENARIO_ROW,
    Span,
    parse,
    plain,
    project,
    render_native,
    unpack,
)
from .simple_textasset import decode, encode
from .snapshot import same

PADDED = "text17380"
EMPTY = "text23322"
TAIL = "text23488"
DAY17 = "3ec8b54d5795d411f84bf2633f9cbacceefb7a0f466f28b621f60a82f9785f86"
DAY28 = "f1103aa5d9724fe75284fe17584ede01ee6431d59ef448f129407cb0fef7699c"
PADDED_SHA = "ee9f35062104b88431337f6bdf3dead346f405f6951e847bbe156351ce64b430"
TAIL_SHA = "93e4e6bd3e8d6a1e2ae39b214317501505c71d7e55dd9311c605fb2380620ca2"
FALLBACK_SHA = "86a9397267f1a4bf11c45cf1e4bee802e7546eb350eadf6e93be65398e9573f6"
PADDED_PREFIX = '"' + PADDED + '\r\n";'
FIXED_PREFIX = '"' + PADDED + '";'
BLANK = EMPTY + ";\r\n"


def require(ok):
    if not ok:
        raise FormatError(
            "identity", "Unexpected English CSV cell, source label or scenario binding"
        )


def _document(native, scenario):
    baseline = parse(project(native, scenario))
    source, _, spans = baseline.state
    entries = list(zip(baseline.units, spans, strict=True))
    text = source.text
    script = decode(scenario).text
    script_pin = sha256(scenario).hexdigest()
    roles = [(m[1], m[2]) for m in SCENARIO_ROW.finditer(script)]
    require(roles and len({key for key, _ in roles}) == len(roles))
    if script_pin == DAY17:
        require(len(roles) == 500 and roles[0] == (PADDED, None))
        if text.startswith(PADDED_PREFIX):
            end = text.find("\r\n", len(PADDED_PREFIX))
            require(end > len(PADDED_PREFIX))
            line = text[: end + 2]
            require(sha256(line.encode()).hexdigest() == PADDED_SHA)
            ((key, boxed),) = csv.reader(
                StringIO(line, newline=""), delimiter=";", strict=True
            )
            require(
                key == PADDED + "\r\n"
                and boxed[0] == boxed[-1] == '"'
                and plain(boxed[1:-1])
            )
            entries.insert(
                0, (Unit(PADDED, boxed[1:-1], order=0), Span(len(PADDED_PREFIX), end))
            )
        else:
            require(text.startswith(FIXED_PREFIX))
    elif script_pin == DAY28:
        require(len(roles) == 1289 and roles[1123] == (EMPTY, None))
        end = text.rfind("\n", 0, len(text) - 1) + 1
        require(
            sha256(text[end:].encode()).hexdigest() == TAIL_SHA
            and entries
            and entries[-1][0].key == TAIL
        )
        entries.pop()
        if "\n" + BLANK in text:
            (line,) = [
                v for v in script.splitlines() if v.lstrip().startswith(EMPTY + ":")
            ]
            require(sha256(line.encode()).hexdigest() == FALLBACK_SHA)
            match = re.fullmatch(
                r'[ \t]*text23322:[ \t]+"((?:\\.|[^"\\])*)"[ \t]*', line
            )
            require(match and plain(match[1]))
            start = text.index("\n" + BLANK) + len(EMPTY) + 2
            entries.insert(
                1123, (Unit(EMPTY, match[1], order=1123), Span(start, start))
            )
    require([(u.key, u.speaker) for u, _ in entries] == roles)
    return replace(
        baseline,
        units=tuple(replace(u, order=i) for i, (u, _) in enumerate(entries)),
        state=(source, scenario, tuple(s for _, s in entries)),
    )


def _render(doc, edits):
    native = render_native(doc, edits)
    current = doc.state[0].text
    if (
        current.startswith(PADDED_PREFIX)
        and PADDED in edits
        and doc.units[0].source != edits[PADDED]
    ):
        edited = decode(native)
        require(edited.text.startswith(PADDED_PREFIX))
        native = encode(edited, FIXED_PREFIX + edited.text[len(PADDED_PREFIX) :])
    return native


def _canonical(before, after, scenario):
    old = _document(before, scenario)
    new = _document(after, scenario)
    edits = {
        b.key: b.source
        for a, b in zip(old.units, new.units, strict=True)
        if a.source != b.source
    }
    require(_render(old, edits) == after)


class _EnglishStory(ChineseStoryPair):
    # Reuse the two-file validation and rebuild loop, with English paths and guards.
    locale_path = LoveMoneyPackage.locale_path
    opaque_unpaired = frozenset()
    validate_context = LoveMoneyPackage.validate_context
    validate_story = staticmethod(_canonical)


class _EnglishText(LoveMoneyNamedText):
    def parse(self, raw, config):
        self.validate_config(config)
        names, inner = split(raw)
        labels = checked_names(names, locale="en")
        doc = _document(*unpack(inner))
        try:
            units = tuple(
                replace(u, speaker=labels[u.speaker]) if u.speaker else u
                for u in doc.units
            )
        except KeyError as exc:
            raise FormatError("identity", "Missing English narrator label") from exc
        return Document(self.format_id, raw, units, (names, doc))

    def render(self, document, translations, config):
        fresh = self.parse(document.raw, config)
        require(same(fresh, document))
        names, doc = fresh.state
        edits = mapping(translations, MAX_ROWS)
        output = envelope(names, project(_render(doc, edits), doc.state[1]))
        verified = self.parse(output, config)
        require(
            verified.units
            == tuple(replace(u, source=edits.get(u.key, u.source)) for u in fresh.units)
        )
        return output


class ExactEnglishText(LoveMoneyLocalizedText):
    format_id = "vn_unity_container:lmrr-en-exact-story-text"
    variant = "lmrr-en-exact-story-v1"
    locales = frozenset(("en",))

    def resolve(self, raw):
        head, body, adapter, cfg = super().resolve(raw)
        if isinstance(adapter, LoveMoneyNamedText):
            adapter = _EnglishText()
        return head, body, adapter, cfg


class ExactEnglishPackage(LoveMoneyLocalizedPackage):
    codec_id = "vn_unity_container:lmrr-en-exact-story"
    variant = ExactEnglishText.variant
    locales = ExactEnglishText.locales

    def __init__(self, cancellation=None):
        self.choices = {"en": LoveMoneyNamedPackage(cancellation)}
        self.choices["en"].story = _EnglishStory(cancellation)


from .lmrr_zh_catalog import LocalCatalogPackage


class EnglishCatalogPackage(LocalCatalogPackage):
    codec_id = 'vn_unity_container:lmrr-en-unity-catalog'
    variant = 'lmrr-en-unity-catalog-v1'
    text_type = ExactEnglishPackage
