# SPDX-License-Identifier: GPL-3.0-only
"""Pinned, inert projection of four independent Milk Inside input responses."""

import ast
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import struct
import unicodedata
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import _frame
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, structural_owner, symbol
from .poemwords import freeze


VARIANT = "steam-1392820-body-alias-v1"
DIALECT = "rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2"
OWNER = 19512
FIELDS = (
    (19521, "b69fe4f90d8da87ee1fbfd0f9b9a997ea8afed50db3f6afb6ca7259caae5daea"),
    (19573, "dec3562a8f1b31a038d86c02d351cd1f57f328c826d2761c01fe3c23b9223ca7"),
    (19625, "c7aeb256c6673e8fa51ceded6c736806530863350ae307a96ce00826d8c5fb26"),
    (19677, "28f8ab9dadd5d63acd722e942801b7ac65092290eef764d30771f90047078caa"),
)
FRAME_PINS = (
    "a0a5f78c1e266d543ea60d420c499c3bce76e2365f8ab9ba46b571b061d5624a",
    "717cd1bc16941a4ec0c6b916a76a3122928db39687864e9789ada98e5f789f72",
    "293e1841c711dd18747b3a4a5870e4dadc9403dff5c024b9bf24698b74403205",
)
ALIAS_SUFFIX = ") or body == "
WORD_LIMIT = 10


def digest(data):
    return sha256(data).hexdigest()


def response(value):
    return type(value) is str and 1 <= len(value) <= WORD_LIMIT and value.isalpha()


def normalized(value):
    return unicodedata.normalize("NFKC", value).casefold()


def unicode_instruction(text):
    raw = text.encode("utf-8")
    return b"X" + struct.pack("<I", len(raw)) + raw


def with_alias(original, value):
    return "(" + original + ALIAS_SUFFIX + "u" + json.dumps(value, ensure_ascii=False)


def original_condition(value, condition_pin):
    if digest(value.encode("utf-8")) == condition_pin:
        return value, None
    original, separator, suffix = value.rpartition(ALIAS_SUFFIX)
    if separator and original.startswith("(") and suffix.startswith('u"'):
        original = original[1:]
        try:
            alias = json.loads(suffix[1:])
        except ValueError:
            alias = None
        if (response(alias) and digest(original.encode("utf-8")) == condition_pin
                and with_alias(original, alias) == value):
            return original, alias
    raise FormatError("native_structure", "The original body predicate structure has changed")


def native_words(original):
    expression = ast.parse(original, mode="eval").body
    terms = expression.values if isinstance(expression, ast.BoolOp) and isinstance(expression.op, ast.Or) else (expression,)
    words = []
    for term in terms:
        if (not isinstance(term, ast.Compare) or not isinstance(term.left, ast.Name)
                or term.left.id != "body" or len(term.ops) != 1 or not isinstance(term.ops[0], ast.Eq)
                or len(term.comparators) != 1 or not isinstance(term.comparators[0], ast.Constant)
                or type(term.comparators[0].value) is not str):
            raise FormatError("native_structure", "Expected a disjunction of direct body string comparisons")
        words.append(term.comparators[0].value)
    return tuple(words)


@dataclass(frozen=True, slots=True)
class Field:
    start: int
    stop: int
    original: str
    alias: str | None
    words: tuple
    representative: str


def check_aliases(fields, aliases):
    used = {normalized(word) for field in fields for word in field.words}
    for value in aliases:
        if value is None:
            continue
        if not response(value):
            raise FormatError("control", "An input alias must have one to ten letters")
        name = normalized(value)
        if name in used:
            raise FormatError("control", "The alias collides with an existing answer or another branch")
        used.add(name)


class MilkBodyAnswers:
    api_version = 1
    format_id = "vn_renpy_container:milk-inside-body-answers"
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(config):
        if freeze(config, limit=1) != {"variant": VARIANT}:
            raise FormatError("config", "Select the exact Milk Inside Steam body-input recipe")

    def scan(self, raw, config):
        self.validate_config(config)
        frame = _frame(raw, DIALECT)
        graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
        if (len(graph.nodes) <= FIELDS[-1][0] or symbol(graph, OWNER) != ("renpy.ast", "If")
                or not structural_owner(graph, OWNER)):
            raise FormatError("native_structure", "The exclusive native branch group is absent")
        entries = graph.nodes[attrs(graph, OWNER)["entries"][0]]
        if entries.kind != "list" or len(entries.children) != len(FIELDS) + 1:
            raise FormatError("native_structure", "The exact branch count has changed")
        fields = []
        for row_id, (leaf, condition_pin) in zip(entries.children, FIELDS):
            row = graph.nodes[row_id]
            node = graph.nodes[leaf]
            if (row.kind != "tuple" or len(row.children) != 2 or node.kind != "unicode"
                    or scalar(graph, row.children[0]) != leaf
                    or frame.payload[node.start:node.stop] != unicode_instruction(node.value)):
                raise FormatError("native_structure", "The native branch operand has changed")
            original, alias = original_condition(node.value, condition_pin)
            words = native_words(original)
            representative = next(word for word in words if word.isascii() and response(word))
            fields.append(Field(node.start, node.stop, original, alias, words, representative))
        canonical = frame.payload
        for field in reversed(fields):
            if field.alias is not None:
                canonical = canonical[:field.start] + unicode_instruction(field.original) + canonical[field.stop:]
        if tuple(map(digest, (canonical, frame.inactive, frame.trailer))) != FRAME_PINS:
            raise FormatError("native_structure", "Non-answer instructions or metadata differ from the pinned source")
        check_aliases(fields, (field.alias for field in fields))
        return frame, tuple(fields)

    def parse(self, raw, config):
        _, fields = self.scan(raw, config)
        units = tuple(Unit(f"body-response-{i+1}", field.alias or field.representative, order=i)
                      for i, field in enumerate(fields))
        return Document(self.format_id, raw, units, digest(raw))

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError("snapshot", "The original input-answer document is required")
        baseline = self.parse(document.raw, config)
        targets = freeze(translations, limit=len(FIELDS))
        if document != baseline or type(document.state) is not str or document.state != baseline.state:
            raise FormatError("snapshot", "The original input-answer document is required")
        document = baseline
        if set(targets) - {unit.key for unit in document.units}:
            raise FormatError("unknown_key", "Unknown input-answer branch")
        frame, fields = self.scan(document.raw, config)
        aliases = []
        for field, unit in zip(fields, document.units, strict=True):
            value = targets.get(unit.key, unit.source)
            if not response(value):
                raise FormatError("control", "An input alias must have one to ten letters")
            aliases.append(None if value == field.representative else value)
        check_aliases(fields, aliases)
        if tuple(aliases) == tuple(field.alias for field in fields):
            return document.raw
        payload = frame.payload
        for field, alias in reversed(tuple(zip(fields, aliases, strict=True))):
            if alias != field.alias:
                value = field.original if alias is None else with_alias(field.original, alias)
                payload = payload[:field.start] + unicode_instruction(value) + payload[field.stop:]
        active = zlib.compress(payload, 9)
        header = (b"RENPY RPC2" + struct.pack("<III", 1, 46, len(frame.inactive))
                  + struct.pack("<III", 2, 46 + len(frame.inactive), len(active)) + bytes(12))
        output = header + frame.inactive + active + frame.trailer
        fresh = self.parse(output, config)
        if fresh.units != tuple(replace(unit, source=targets.get(unit.key, unit.source)) for unit in document.units):
            raise FormatError("verification", "The fresh input-answer projection differs from the requested edit")
        return output
