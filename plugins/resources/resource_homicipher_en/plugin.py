# SPDX-License-Identifier: GPL-3.0-only
"""Read inert English literal arguments, never the Tyrano interpreter."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from scriptneko.sdk import Document, FormatError, Unit

CONFIG = {"variant": "homicipher-en-macros-v1"}
TAG = re.compile(r'\[(EN(?:sut|[bcnlvg])?)\s+([^\[\]\n]{1,2048})\]')
TEXT = re.compile(r'(?:^|\s)t="([^"]*)"')
ASSIGN = re.compile(r"""\s*tf\.LA\s*=\s*(?:'[^'\\]*'\s*\+\s*)?(?:sf\.(?:C\d{2}|na)|f\.nameQ)(?:\s*\+\s*'[^'\\]*'(?:\s*\+\s*sf\.C\d{2}\s*\+\s*'[^'\\]*')?)?\s*""")
CN = re.compile(r'\[CN(1\d|2\d|3[1-4]|90|95|97|98|99)\]')
LANGUAGE = re.compile(r'(?:\[(?:JP|SC|TC)(?:[a-z]*)\s+[^\[\]]*\])+')
BLOCKS = {"iscript": "endscript", "macro": "endmacro", "html": "endhtml", "ignore": "endignore"}


@dataclass(frozen=True)
class Field:
    start: int
    end: int
    expression: bool


def check(value, expression):
    if (type(value) is not str or not value or len(value) > 1024 or value.strip() != value
            or any(c in '"\\[]<>%&|=\ufeff' or not c.isprintable() and c != '\u3000' for c in value)
            or expression and "'" in value):
        raise FormatError("text", "Unsafe or empty literal in an English text argument")


class English:
    api_version = 1
    format_id = "resource_homicipher_en:english"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError("config", "Expected English macro projection v1")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > 2**21:
            raise FormatError("limit", "Expected bounded scene bytes")
        try:
            text = raw.decode("utf-8")
        except UnicodeError as exc:
            raise FormatError("encoding", "Expected UTF-8") from exc
        units, fields = [], []
        offset = 0
        speaker = block = None
        for number, line in enumerate(text.splitlines(True), 1):
            start = offset + len(line) - len(line.lstrip())
            offset += len(line)
            line = line.strip()
            if not line or line.startswith(";"):
                continue
            if block:
                if line == block:
                    block = None
                continue
            if line.startswith("/*"):
                block = None if line.endswith("*/") else "*/"
                speaker = None
                continue
            opener = re.match(r'\[(iscript|macro|html|ignore)\b', line)
            if opener:
                block = "[" + BLOCKS[opener[1]] + "]"
                speaker = None
                continue
            actor = CN.fullmatch(line)
            if actor:
                slot = {"95": "11", "98": "99"}.get(actor[1], actor[1])
                speaker = None if slot in ("97", "99") else "sf.C" + slot
                continue
            if LANGUAGE.fullmatch(line) or line == "[NEE]":
                continue
            if not line.startswith("[EN"):
                speaker = None
                continue
            cursor = 0
            for index, tag in enumerate(TAG.finditer(line)):
                if tag.start() != cursor:
                    raise FormatError("syntax", "Unrecognized English command sequence")
                cursor = tag.end()
                values = list(TEXT.finditer(tag[2]))
                if not values or len(values) > 1 and not (tag[1] == "ENn" and len(values) == 2 and values[0][1].isdigit()):
                    raise FormatError("syntax", "Ambiguous literal argument")
                arg = values[-1]
                expr = tag[1] in ("ENv", "ENg")
                if expr and not ASSIGN.fullmatch(arg[1]):
                    raise FormatError("syntax", "Unsupported dynamic name expression")
                fragments = [(m.start(1), m[1]) for m in re.finditer(r"'([^']*)'", arg[1])] if expr else [(0, arg[1])]
                for part, (pos, value) in enumerate(fragments):
                    first = start + tag.start(2) + arg.start(1) + pos + len(value) - len(value.lstrip())
                    value = value.strip()
                    if not value:
                        continue
                    check(value, expr)
                    key = f"line-{number:05d}-{index}-{part}"
                    units.append(Unit(key, value, speaker=speaker, order=len(units)))
                    fields.append(Field(first, first + len(value), expr))
                    if len(units) > 20000:
                        raise FormatError("limit", "Too many English arguments")
            if cursor != len(line):
                raise FormatError("syntax", "Unsupported English line")
        if block:
            raise FormatError("syntax", "Unclosed opaque block")
        return Document(self.format_id, raw, tuple(units), tuple(fields))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError("snapshot", "Expected a document and translation map")
        doc = self.parse(document.raw, config)
        if doc != document or set(translations) - {u.key for u in doc.units}:
            raise FormatError("snapshot", "Invalid document or unknown identifier")
        text = doc.raw.decode("utf-8")
        chunks, cursor, expected = [], 0, []
        for u, field in zip(doc.units, doc.state, strict=True):
            new = translations.get(u.key, u.source)
            check(new, field.expression)
            chunks.extend([text[cursor:field.start], new])
            cursor = field.end
            expected.append((u.key, new, u.speaker))
        result = ("".join(chunks) + text[cursor:]).encode("utf-8")
        if [(u.key, u.source, u.speaker) for u in self.parse(result, config).units] != expected:
            raise FormatError("syntax", "Edit changed the native argument projection")
        return result


def setup(context):
    from .full import EnglishFull
    from .icons import Icons
    context.register_format(English())
    context.register_format(EnglishFull())
    context.register_image_codec(Icons())

