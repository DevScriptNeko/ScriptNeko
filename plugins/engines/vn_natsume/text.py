# SPDX-License-Identifier: GPL-3.0-only
"""Japanese StringTable objects with stable key IDs and native talker pointers."""

from collections.abc import Mapping
from hashlib import sha256
from struct import pack
import re
from scriptneko.sdk import Document, Unit, FormatError, GameAssetError
from plugins.vn_unity_container.investigations_localization_strings import (
    Reader,
    string,
    Table,
    Row,
    masked,
)
from plugins.vn_unity_container.snapshot import same
from plugins.vn_unity_container.freeze import mapping
from .bindings import SPEAKERS, SHAPES, LABELS

CFG = {"variant": "natsume-ja-steam-2022-v1"}
PAGE = "adv_page_ja"
NAMES = "common_character_ja"
MAX = 8 * 1024**2
CONTROL = re.compile(
    r"\\[nrt]|<[^<>\r\n]+>|\{[^{}\r\n]*\}|%[0-9.]*[sdif]|[\r\n\t\\{}<>]"
)


def require(ok):
    if not ok:
        raise FormatError(
            "layout", "Unexpected Japanese table, character key or protected formatting"
        )


def table(raw, *, verify=True):
    require(type(raw) is bytes and 56 <= len(raw) <= MAX)
    try:
        r = Reader(raw, 0)
        require(r.take(28)[12:16] == b"\1\0\0\0")
        name = string(r)
        require(re.fullmatch(r"[A-Za-z0-9_]{1,90}_ja", name) and string(r) == "ja")
        file_id, path = r.number("i"), r.number("q")
        require(file_id == 1 and path != 0)
        r.take(8 * r.count(1))
        keys = set()
        rows = []
        for _ in range(r.count(25000)):
            key = r.number("q")
            require(key > 0 and key not in keys)
            keys.add(key)
            start = r.pos
            value = string(r)
            rows.append(Row(key, start, r.pos, value))
            r.take(8 * r.count(1))
        require(len(raw) - r.pos in (8, 116, 140))
        t = Table(name, file_id, path, tuple(rows))
        if verify:
            require(sha256(masked(raw, t)).hexdigest() == SHAPES.get(name))
        return t
    except (GameAssetError, ValueError, UnicodeError) as e:
        raise FormatError("layout", "Malformed localization object") from e


class Text:
    version = "1.0.0"
    format_id = "vn_natsume:japanese"
    api_version = 1

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) == CFG)

    def parse(self, raw, config):
        self.validate_config(config)
        t = table(raw)
        names = LABELS if t.name == PAGE else {}
        units = tuple(
            Unit(
                row.unit, row.source, speaker=names.get(SPEAKERS.get(row.key)), order=i
            )
            for i, row in enumerate(t.rows)
            if row.source.strip()
        )
        return Document(self.format_id, raw, units, t)

    def render(self, document, translations, config):
        require(type(document) is Document)
        doc = self.parse(document.raw, config)
        try:
            targets = mapping(translations, 25000)
        except ValueError as e:
            raise FormatError("mapping", "Invalid translations") from e
        require(same(doc, document) and set(targets) <= {u.key for u in doc.units})
        t = doc.state
        raw = doc.raw
        chunks = []
        at = 0
        length = len(doc.raw)
        for row in t.rows:
            if row.unit not in targets:
                continue
            val = targets[row.unit]
            require(
                type(val) is str
                and 0 < len(val) <= 65536
                and val.strip()
                and "\0" not in val
            )
            require(CONTROL.findall(row.source) == CONTROL.findall(val))
            if val == row.source:
                continue
            try:
                body = val.encode("utf8")
            except UnicodeError as e:
                raise FormatError("encoding", "Invalid UTF-8 input") from e
            length += 4 + len(body) + (-len(body) % 4) - (row.end - row.start)
            require(len(body) <= 65536 and length <= MAX)
            chunks.extend(
                [
                    raw[at : row.start],
                    pack("<I", len(body)),
                    body,
                    bytes(-len(body) % 4),
                ]
            )
            at = row.end
        chunks.append(raw[at:])
        result = b"".join(chunks)
        after = self.parse(result, config)
        require(
            [(u.key, u.source, u.speaker) for u in after.units]
            == [(u.key, targets.get(u.key, u.source), u.speaker) for u in doc.units]
        )
        return result
