# SPDX-License-Identifier: GPL-3.0-only
"""Locale-pinned text shown by Until Then's in-game websites."""
from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans
from .articles import LiamsonArticles, fingerprint


ID = "vn_until_then_articles:local-sites"
VARIANT = "until-then-local-sites-body-fields-v1"
FIELDS = {
    "landimu": ("name", "description"),
    "matchy": ("bio", "description"),
    "minds_alike": ("title", "body"),
}
SCHEMAS = {
    "landimu": frozenset(("name", "description", "photos", "price", "recommended")),
    "matchy": frozenset(("name", "age", "bio", "pictures")),
    "minds_alike": frozenset(("author", "body", "date", "title")),
}
COUNTS = {"landimu": 3, "matchy": 12, "minds_alike": 1}
ATTRIBUTION = {"matchy": "name", "minds_alike": "author"}
LIMIT = 64 * 1024


def config(kind, locale):
    return {"variant": VARIANT, "kind": kind, "locale": locale}


def structure(raw, kind):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise FormatError("limit", "Expected a bounded localized website table")
    try:
        text = raw.decode("utf-8-sig", "strict")
    except UnicodeDecodeError as error:
        raise FormatError("encoding", "Localized website tables require strict UTF-8") from error
    root = parse_json_spans(text)
    if kind == "matchy":
        if root.kind != "object" or set(root.value) != {"profiles"}:
            raise FormatError("layout", "Unexpected native Matchy root")
        root = json_field(root, "profiles")
    if root.kind != "object" or len(root.value) != COUNTS[kind]:
        raise FormatError("layout", "Unexpected native localized website row count")
    units, spans = [], []
    for identity, record in root.value.items():
        if not re.fullmatch(r"[^/\x00-\x1f]{1,128}", identity) or record.kind != "object":
            raise FormatError("layout", "Unexpected native website row")
        keys = set(record.value)
        schema = SCHEMAS[kind]
        if (schema - keys or (keys - schema - {"description", "liked", "force_match"} if kind == "matchy" else keys - schema)):
            raise FormatError("layout", "Unexpected native website field set")
        speaker = None
        if author := ATTRIBUTION.get(kind):
            speaker = json_literal(json_field(record, author))
            if not speaker or not speaker.strip() or len(speaker) > 200 or "\0" in speaker:
                raise FormatError("layout", "Invalid native website byline")
        for name in FIELDS[kind]:
            field = json_field(record, name)
            if field is None and (kind, name) == ("matchy", "description"):
                continue
            body = json_literal(field)
            if body is None or len(body) > 32768 or "\0" in body:
                raise FormatError("layout", "Unexpected native website text")
            if not body.strip():
                continue
            try:
                body.encode("utf-8", "strict")
            except UnicodeEncodeError as error:
                raise FormatError("encoding", "Invalid Unicode in native website text") from error
            address = identity.replace("~", "~0") + "/" + name
            if kind == "matchy":
                address = "profiles/" + address
            units.append(Unit(address, body, speaker=speaker, order=len(units)))
            spans.append((field.start, field.end))
    return text, tuple(units), tuple(spans)


class LocalSites(LiamsonArticles):
    format_id = ID

    def validate_config(self, selected):
        if (not isinstance(selected, Mapping) or set(selected) != {"variant", "kind", "locale"}
                or selected["variant"] != VARIANT or type(selected["kind"]) is not str
                or type(selected["locale"]) is not str or selected["kind"] not in FIELDS
                or (selected["kind"], selected["locale"]) not in self.pins):
            raise FormatError("config", "Select a pinned native website table and locale")

    def parse(self, raw, selected):
        self.validate_config(selected)
        kind, locale = selected["kind"], selected["locale"]
        text, units, spans = structure(raw, kind)
        if fingerprint(raw, text, units, spans) != self.pins[kind, locale]:
            raise FormatError("integrity", "Website metadata, identities or markup changed")
        return Document(self.format_id, raw, units, spans)
