# SPDX-License-Identifier: GPL-3.0-only
"""Exact Sound of Drop English save-slot caption format."""

import ast
from collections.abc import Mapping
from hashlib import sha256
import json
from types import SimpleNamespace

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .common_templates import rewrite
from .compiled import _frame
from .compiled_graph import parse_graph
from .projection_graph import attrs, scalar, symbol


VARIANT = "rpyc-7.1.1.929-unlocked-literals-v1"
DISPLAY = ("renpy.text.text", "Text")
TAIL = ast.dump(ast.parse("FileSlotName(i, columns * rows).zfill(2)", mode="eval").body)
FORMAT_ID = "vn_sound_drop_native:save-slot-caption"
FORMAT_CONFIG = {"variant": "steam-en-383460-save-slot-caption-v1"}
UNIT = "save-slot-caption"
IMMUTABLE_SHA256 = (
    "dda2a30247d9a235d53d3c93dad9cd27e87e0d6b65f20387557ea8e7e53d17a1",
    "4790f4ab79a3707a74b66c11808f88575d6d898af1a8d0fb9e6c01994b658147",
    "04900c4622e7c5342e21701229281c9af8b002308bdd759680f6bccbd539e90d",
    "b90a9f76741423b4f2d234ef897d68b53ed73e89df3c94699d990b43b9938800",
    "56c082bef367730995c9f440f7140e832ac9922782b6d21d62f16f03f0060d04",
)



def graph(raw):
    return parse_graph(_frame(raw, VARIANT).payload, Cancellation(), symbolic_items=True, ascii_int=True)


def caption(raw):
    document = graph(raw)
    eligible = []
    for owner in range(len(document.nodes)):
        if symbol(document, owner) != ("renpy.sl2.slast", "SLDisplayable"):
            continue
        fields = attrs(document, owner)
        location = document.nodes[fields["location"][0]].children
        if document.nodes[location[-1]].value != 363:
            continue
        display = document.nodes[fields["displayable"][0]]
        positions = document.nodes[fields["positional"][0]]
        if display.value != DISPLAY or len(positions.children) != 1:
            continue
        expression, = positions.children
        leaf = scalar(document, expression)
        assert leaf is not None and symbol(document, expression) == ("renpy.ast", "PyExpr")
        assert len(document.incoming[leaf]) == 1
        program = document.nodes[leaf].value
        body = ast.parse(program, mode="eval").body
        assert isinstance(body, ast.BinOp) and isinstance(body.op, ast.Add)
        assert isinstance(body.left, ast.Constant) and isinstance(body.left.value, str)
        assert ast.dump(body.right) == TAIL
        assert body.left.lineno == body.left.end_lineno == 1
        assert program.isascii()
        node = document.nodes[leaf]
        eligible.append((body.left.value, program, body.left.col_offset, body.left.end_col_offset,
                         SimpleNamespace(node=leaf, start=node.start, stop=node.stop)))
    selected, = eligible
    return selected


class SaveSlotCaption:
    api_version = 1
    version = "1.0.0"
    format_id = FORMAT_ID

    def parse(self, raw, config):
        if not isinstance(config, Mapping) or dict(config) != FORMAT_CONFIG:
            raise FormatError("config", "Select the qualified Sound of Drop save-slot caption.")
        try:
            text, program, begin, end, position = caption(raw)
        except (AssertionError, SyntaxError, KeyError, IndexError, ValueError) as error:
            raise FormatError("source_fingerprint", "The Sound of Drop save-slot source differs.") from error
        frame = _frame(raw, VARIANT)
        immutable = (frame.payload[:position.start], frame.payload[position.stop:], frame.inactive, frame.trailer,
                     (program[:begin] + program[end:]).encode("ascii"))
        if tuple(sha256(part).hexdigest() for part in immutable) != IMMUTABLE_SHA256:
            raise FormatError("source_fingerprint", "The Sound of Drop save-slot source differs.")
        self.check_text(text)
        return Document(self.format_id, raw, (Unit(UNIT, text),), None)

    @staticmethod
    def check_text(text):
        if (type(text) is not str or not text.strip() or len(text) > 200
                or any(ch in "[]{}" or not ch.isprintable() for ch in text)):
            raise FormatError("control", "Use a plain caption without markup or substitutions.")

    def render(self, document, translations, config):
        checked = self.parse(document.raw, config)
        if checked != document:
            raise FormatError("snapshot", "The Sound of Drop save-slot document changed.")
        if not isinstance(translations, Mapping) or set(translations) - {UNIT}:
            raise FormatError("unknown_key", "Only the qualified save-slot caption can be edited.")
        text, program, begin, end, position = caption(checked.raw)
        target = translations.get(UNIT, text)
        self.check_text(target)
        if target == text:
            return checked.raw
        replacement = program[:begin] + "u" + json.dumps(target, ensure_ascii=False) + program[end:]
        # The Ren'Py 7.1 runtime uses Python 2. A Unicode literal preserves non-ASCII labels.
        replacement = replacement.encode("ascii", "backslashreplace").decode("ascii")
        output = rewrite(_frame(checked.raw, VARIANT), (position,), {position.node: replacement})
        if self.parse(output, config).units != (Unit(UNIT, target),):
            raise FormatError("verification", "The localized save-slot caption did not round trip.")
        return output

