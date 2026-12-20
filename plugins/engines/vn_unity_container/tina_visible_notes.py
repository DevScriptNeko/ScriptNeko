# SPDX-License-Identifier: GPL-3.0-only
"""Private four-row projection of the exact Christmas Tina notebook resource."""

import json
import re
from hashlib import sha256

from .freeze import configuration, mapping
from .simple_textasset import decode, encode
from .snapshot import same
from .tina_ui import Row, fail, plain, quote
from scriptneko.sdk import Document, Unit


FORMAT = "vn_unity_container:tina-notebook-recovered"
VARIANT = "tina-english-folder-note-recovery-v1"
CONFIG = {"variant": VARIANT}
PREFIX = bytes.fromhex("0a0000004e6f74655465787453430000")
FRAME = "6cb26c4bc697cfcbfe6624619b47d588ee1024240ed9d94518f93e21ea69cf5b"
TOKEN_BODY = re.compile(rb'msgstr [^\r\n]+(?:\r\n"[^\r\n]+)*')
NOTES = (
    ("NOTE009", 9, 2, "694763eba0b7432390f4d0a958811d421da37f1624ea74dc999ca5bdfcca4da1"),
    ("NOTE013", 13, 2, "3d73eee9e874ddb1abc7ed5a4692f5be49f159aa0ad9a0c438683bc0a214b1fe"),
    ("NOTE027", 27, 2, "a5f448ee96e057831a9e7d119e650ae60ef5e12e76fb03f66bc3b69ec971d249"),
    ("NOTE048", 47, 3, "24c4d3e9a615aed8b7d23bfdabbb8aca6b6b21a4ad924ef3b8ebe052e27921ec"),
)


def digest(raw):
    return sha256(raw).hexdigest()


def native_stock_value(body):
    fields = tuple(field.decode("utf8") for field in body[7:].split(b"\r\n"))
    if fields[0] != '""' or sum(field.endswith("。") for field in fields) != 1:
        fail("edition", "Unexpected notebook continuation shape")
    # The pinned stock parser removes both boundary characters before unescaping.
    # Exact hashes limit this behavior to the four observed records.
    return "".join(field[1:-1].replace(r"\n", "\n").replace(r'\"', '"') for field in fields)


def encoded_value(text):
    return b"msgstr " + json.dumps(text, ensure_ascii=False).encode("utf8", "strict")


def notebook_rows(raw):
    selected, frame = [], []
    previous_end = 0
    for label, ordinal, breaks, stock in NOTES:
        prefix = f'msgctxt "CONFIGSETTING.NOTE.NOTETEXT.{label}"\r\n'.encode("ascii")
        start = raw.find(prefix, previous_end)
        if start < 0:
            fail("edition", "A qualified notebook record is missing")
        start += len(prefix)
        match = TOKEN_BODY.match(raw, start)
        if match is None:
            fail("edition", "A qualified notebook value is missing")
        end = match.end()
        body = match.group()
        if digest(body) == stock:
            value = native_stock_value(body)
        else:
            value = quote(body[7:])
            if body != encoded_value(value):
                fail("edition", "A changed notebook value must use canonical quoting")
        if not plain(value) or value.count("\n") != breaks:
            fail("text", "Preserve the qualified plain notebook line breaks")
        frame.extend((raw[previous_end:start], b"<qualified-note-value>"))
        selected.append(Row(f"entry-{ordinal:06d}", value, start, end))
        previous_end = end
    frame.append(raw[previous_end:])
    if digest(b"".join(frame)) != FRAME:
        fail("edition", "Native notebook data outside the four values changed")
    return tuple(selected)


class TinaVisibleNotes:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    @staticmethod
    def validate_config(config):
        try:
            actual = configuration(config)
        except ValueError as error:
            fail("config", str(error))
        if actual != CONFIG:
            fail("config", "Select the exact detached Tina notebook profile")

    def parse(self, raw, config):
        self.validate_config(config)
        native = decode(raw)
        if native.prefix != PREFIX or native.bom:
            fail("edition", "Unexpected notebook TextAsset")
        rows = notebook_rows(native.text.encode("utf8"))
        return Document(
            FORMAT, raw, tuple(Unit(row.key, row.value, order=i) for i, row in enumerate(rows)), rows
        )

    def render(self, document, translations, config):
        if type(document) is not Document:
            fail("snapshot", "Expected an original notebook document")
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "Notebook document snapshot changed")
        try:
            changes = mapping(translations, len(NOTES))
        except ValueError as error:
            fail("mapping", str(error))
        known = {row.key: row.value for row in baseline.state}
        if any(
            key not in known or not plain(value) or value.count("\n") != known[key].count("\n")
            for key, value in changes.items()
        ):
            fail("text", "Edit only qualified notebook text with the original line breaks")
        native = decode(baseline.raw)
        source = native.text.encode("utf8")
        parts, previous_end = [], 0
        for row in baseline.state:
            target = changes.get(row.key, row.value)
            body = source[row.start:row.end] if target == row.value else encoded_value(target)
            parts.extend((source[previous_end:row.start], body))
            previous_end = row.end
        parts.append(source[previous_end:])
        output = encode(native, b"".join(parts).decode("utf8"))
        fresh = self.parse(output, config)
        if {unit.key: unit.source for unit in fresh.units} != (known | changes):
            fail("snapshot", "Notebook contexts changed during native encoding")
        if not same(document, baseline):
            fail("snapshot", "Notebook snapshot changed during capture")
        return output
