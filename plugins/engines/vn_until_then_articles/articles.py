# SPDX-License-Identifier: GPL-3.0-only
"""Exact locale-pinned Until Then article body and byline projection."""
from collections.abc import Mapping
from hashlib import sha256
import json
import re

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans


ID = "vn_until_then_articles:liamson-times"
VARIANT = "until-then-liamson-article-body-v1"
FIELDS = {"author", "body", "date", "related", "time"}
MARKUP = re.compile(r"\[url\][\s\S]*?\[/url\]|\[[^\[\]\r\n]{0,1024}\]|[\[\]]", re.IGNORECASE)
LIMIT = 192 * 1024


def config(locale):
    return {"variant": VARIANT, "locale": locale}


def structure(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise FormatError("limit", "Expected a bounded native Liamson Times table")
    try:
        text = raw.decode("utf-8-sig", "strict")
    except UnicodeDecodeError as error:
        raise FormatError("encoding", "Liamson Times tables require strict UTF-8") from error
    root = parse_json_spans(text)
    if root.kind != "object" or len(root.value) != 28:
        raise FormatError("layout", "Unexpected native Liamson Times table size")
    spans, units = [], []
    for identity, row in root.value.items():
        if not re.fullmatch(r"[a-z0-9-]{1,80}", identity) or row.kind != "object" or set(row.value) != FIELDS:
            raise FormatError("layout", "Unexpected native Liamson Times article row")
        node = json_field(row, "body")
        author = json_literal(json_field(row, "author"))
        body = json_literal(node)
        if (not body or not body.strip() or "\0" in body or not author or not author.strip()
                or len(author) > 200 or len(body) > 32768):
            raise FormatError("layout", "Unexpected body or source byline")
        spans.append((node.start, node.end))
        units.append(Unit(identity + "/body", body, speaker=author, order=len(units)))
    return text, tuple(units), tuple(spans)


def fingerprint(raw, text, units, spans):
    # Digest the exact wire outside bodies, including spacing, BOM, sources,
    # links and bylines. Authenticate the markup in each editable body as well.
    tape = []
    previous = 0
    for (start, end), unit in sorted(zip(spans, units, strict=True)):
        tape.append((text[previous:start], MARKUP.findall(unit.source)))
        previous = end
    tape.append((text[previous:], []))
    frozen = json.dumps([raw.startswith(b"\xef\xbb\xbf"), tape], ensure_ascii=False, separators=(",", ":"))
    return sha256(frozen.encode("utf-8", "strict")).hexdigest()


class LiamsonArticles:
    api_version = 1
    format_id = ID
    version = "1.0.0"

    def __init__(self, pins):
        self.pins = dict(pins)

    def validate_config(self, selected):
        if (not isinstance(selected, Mapping) or set(selected) != {"variant", "locale"}
                or selected["variant"] != VARIANT or selected["locale"] not in self.pins):
            raise FormatError("config", "Select an exact Liamson Times native locale")

    def parse(self, raw, selected):
        self.validate_config(selected)
        text, units, spans = structure(raw)
        if fingerprint(raw, text, units, spans) != self.pins[selected["locale"]]:
            raise FormatError("integrity", "Liamson Times bylines, metadata or body markup changed")
        return Document(ID, raw, units, spans)

    def render(self, document, replacements, selected):
        baseline = self.parse(document.raw, selected)
        if baseline != document or baseline.state != document.state or not isinstance(replacements, Mapping):
            raise FormatError("snapshot", "Expected an inspected native article table")
        if replacements.keys() - {u.key for u in baseline.units}:
            raise FormatError("field", "Unknown article body")
        output = baseline.raw.decode("utf-8-sig", "strict")
        for (start, end), unit in sorted(zip(baseline.state, baseline.units, strict=True), reverse=True):
            target = replacements.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if type(target) is not str or not target.strip() or "\0" in target or len(target) > 32768:
                raise FormatError("text", "Expected a nonempty bounded article body")
            output = output[:start] + json.dumps(target, ensure_ascii=False) + output[end:]
        prefix = b"\xef\xbb\xbf" if baseline.raw.startswith(b"\xef\xbb\xbf") else b""
        try:
            result = prefix + output.encode("utf-8", "strict")
        except UnicodeEncodeError as error:
            raise FormatError("encoding", "Article translation requires valid Unicode") from error
        reopened = self.parse(result, selected)
        if [(u.key, u.source, u.speaker) for u in reopened.units] != [
                (u.key, replacements.get(u.key, u.source), u.speaker) for u in baseline.units]:
            raise FormatError("identity", "Article body round trip changed identity or byline")
        return result
