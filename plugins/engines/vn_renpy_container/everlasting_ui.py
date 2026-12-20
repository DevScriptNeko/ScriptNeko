# SPDX-License-Identifier: GPL-3.0-only
"""Edit only the qualified visible literals in one native Everlasting locale table."""

import ast
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json
import struct
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import _controls, _frame
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, symbol
from .everlasting_ui_pins import PINS as PREVIOUS
from .everlasting_extra_locale_pins import EXTRA

PINS = PREVIOUS | EXTRA


FORMAT = "vn_renpy_container:everlasting-ui-table"
DIALECT = "rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2"
TABLE_LIMIT = 64 * 1024
SOURCE_LIMIT = 96 * 1024
TEXT_LIMIT = 4096
PLACEHOLDER = b"SCRIPTNEKO_UI_LITERAL"
ACTOR_MAGIC = b"SNEULC\x01"
ACTOR_LIMIT = 8192
ENGLISH_ROLE_ACTOR_SHA = '7ea31eafcc843f847500512545c57ef462e25f8098cf3782b48d77194181d915'


def _check(condition):
    if not condition:
        raise FormatError("source_fingerprint", "Expected an exact Everlasting Summer locale table")


def _hash(data):
    return sha256(data).hexdigest()


def actor_payload(roles):
    return json.dumps(roles, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def actor_header(roles, locale, *, english_role=False):
    payload = actor_payload(roles)
    _check(len(payload) <= ACTOR_LIMIT and _hash(payload) == (ENGLISH_ROLE_ACTOR_SHA if locale == "en" and english_role else PINS[locale]["actor_lookup_sha256"]))
    return ACTOR_MAGIC + struct.pack("<I", len(payload)) + payload


def split_actor_document(raw, locale, *, english_role=False):
    start = len(ACTOR_MAGIC) + 4
    _check(type(raw) is bytes and start < len(raw) <= 32 * 1024**2 and raw.startswith(ACTOR_MAGIC))
    size, = struct.unpack_from("<I", raw, len(ACTOR_MAGIC))
    end = start + size
    _check(0 < size <= ACTOR_LIMIT and end < len(raw))
    payload = raw[start:end]
    _check(_hash(payload) == (ENGLISH_ROLE_ACTOR_SHA if locale == "en" and english_role else PINS[locale]["actor_lookup_sha256"]))
    return json.loads(payload), raw[:end], raw[end:]


def _tokens(text):
    controls = _controls(text, english_percent=True, python_percent=True)
    if not controls or not controls[1] or len(text) > TEXT_LIMIT:
        raise FormatError("control", "The translation must use the qualified screen text controls")
    return _hash(json.dumps(controls[0], ensure_ascii=True).encode("ascii"))


def _structure(raw, locale, cancellation):
    _check(type(raw) is bytes and 0 < len(raw) <= TABLE_LIMIT)
    pins = PINS[locale]
    frame = _frame(raw, DIALECT)
    _check(_hash(frame.inactive) == pins["inactive_slot_sha256"]
           and _hash(frame.trailer) == pins["source_trailer_sha256"])
    graph = parse_graph(frame.payload, cancellation, symbolic_items=True, ascii_int=True)
    fields = attrs(graph, 28) if len(graph.nodes) > 28 else None
    _check(fields is not None and "code" in fields)
    code = fields["code"][0]
    _check(symbol(graph, code) == ("renpy.ast", "PyCode"))
    state = graph.nodes[code].state
    _check(state is not None and len(graph.nodes[state].children) >= 2)
    entry = graph.nodes[state].children[1]
    leaf = scalar(graph, entry)
    node = graph.nodes[entry if leaf is None else leaf]
    _check(node.kind == "unicode" and isinstance(node.value, str))
    program = node.value.encode("utf-8", "strict")
    _check(len(program) <= SOURCE_LIMIT and frame.payload[node.start:node.start + 1] == b"X"
           and _hash(frame.payload[:node.start]) == pins["graph_prefix_sha256"]
           and _hash(frame.payload[node.stop:]) == pins["graph_suffix_sha256"])
    try:
        tree = ast.parse(program, mode="exec")
    except (SyntaxError, ValueError, RecursionError) as error:
        raise FormatError("source_fingerprint", "Invalid native Everlasting Summer table") from error
    declaration = tree.body[0] if tree.body else None
    _check(isinstance(declaration, ast.Assign) and len(declaration.targets) == 1
           and isinstance(declaration.targets[0], ast.Name) and declaration.targets[0].id == "translation_" + pins.get("native_table_code", locale)
           and isinstance(declaration.value, ast.Dict))
    offsets = [0]
    for line in program.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    literals = [value for value in declaration.value.values
                if isinstance(value, ast.Constant) and isinstance(value.value, str)]
    spans, parts, start = [], [], 0
    for ordinal in pins["field_ordinals_among_string_values"]:
        _check(ordinal < len(literals))
        value = literals[ordinal]
        a = offsets[value.lineno - 1] + value.col_offset
        b = offsets[value.end_lineno - 1] + value.end_col_offset
        _check(start <= a < b <= len(program))
        parts.extend((program[start:a], PLACEHOLDER))
        spans.append((a, b, value.value))
        start = b
    parts.append(program[start:])
    _check(_hash(b"".join(parts)) == pins["code_outside_qualified_values_sha256"])
    return frame, node, program, spans


def check_table(raw, locale, cancellation):
    """Validate all immutable program bytes and each locale's original control signature."""
    frame, node, program, spans = _structure(raw, locale, cancellation)
    _check([_tokens(value) for _, _, value in spans] == PINS[locale]["control_signatures"])
    return frame, node, program, spans


class EverlastingUiTable:
    api_version = 1
    version = "1.0.0"
    format_id = FORMAT
    can_write = True

    def __init__(self, cancellation=None):
        self.cancel = cancellation if cancellation is not None else Cancellation()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"locale"}
                or type(config["locale"]) is not str or config["locale"] not in PINS):
            raise FormatError("config", "Select the exact Everlasting Summer UI locale")

    def parse(self, raw, config):
        self.validate_config(config)
        _, _, _, spans = check_table(raw, config["locale"], self.cancel)
        units = tuple(Unit(f"screen-{index:03d}", text, order=index)
                      for index, (_, _, text) in enumerate(spans))
        return Document(self.format_id, raw, units, None)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError("snapshot", "Expected the original Everlasting Summer UI document")
        locale = config["locale"]
        original = document.raw
        frame, node, program, spans = check_table(original, locale, self.cancel)
        stock = tuple(Unit(f"screen-{index:03d}", text, order=index)
                      for index, (_, _, text) in enumerate(spans))
        snapshot = Document(self.format_id, original, stock, None)
        if document.state is not None or document != snapshot:
            raise FormatError("snapshot", "The Everlasting Summer UI snapshot changed")
        if (not isinstance(translations, Mapping) or len(translations) > len(stock)):
            raise FormatError("mapping", "Expected a bounded mapping of Everlasting Summer UI fields")
        known, targets, declared = {unit.key for unit in stock}, {}, len(translations)
        for key, value in translations.items():
            if (len(targets) >= declared or type(key) is not str or key not in known or key in targets
                    or type(value) is not str or len(value) > TEXT_LIMIT):
                raise FormatError("mapping", "Expected unique keys and bounded text from the qualified UI projection")
            targets[key] = value
        if len(targets) != declared or len(translations) != declared:
            raise FormatError("mapping", "The mapping changed during capture")
        if document.state is not None or document != snapshot:
            raise FormatError("snapshot", "The Everlasting Summer UI snapshot changed during capture")
        pieces, start, expected = [], 0, []
        signatures = PINS[locale]["control_signatures"]
        for (begin, end, old), unit, signature in zip(spans, stock, signatures, strict=True):
            self.cancel.check()
            value = targets.get(unit.key, old)
            expected.append(replace(unit, source=value))
            if value != old:
                if _tokens(value) != signature:
                    raise FormatError("control", "The translation changes a native display control")
                try:
                    literal = ("u" + json.dumps(value, ensure_ascii=False)).encode("utf-8", "strict")
                except UnicodeError as error:
                    raise FormatError("encoding", "Everlasting Summer screen text must be valid Unicode") from error
                pieces.extend((program[start:begin], literal))
                start = end
        if not pieces:
            return original
        pieces.append(program[start:])
        data = b"".join(pieces)
        _check(len(data) <= SOURCE_LIMIT)
        payload = (frame.payload[:node.start] + b"X" + struct.pack("<I", len(data)) + data + frame.payload[node.stop:])
        active = zlib.compress(payload, 9)
        output = (b"RENPY RPC2" + struct.pack("<III", 1, 46, len(frame.inactive))
                  + struct.pack("<III", 2, 46 + len(frame.inactive), len(active)) + bytes(12)
                  + frame.inactive + active + frame.trailer)
        if self.parse(output, config).units != tuple(expected):
            raise FormatError("verification", "The Everlasting Summer UI edits did not reopen exactly")
        return output

    def parse_with_cancellation(self, raw, config, cancellation):
        return type(self)(cancellation).parse(raw, config)

    def render_with_cancellation(self, document, translations, config, cancellation):
        return type(self)(cancellation).render(document, translations, config)
