# SPDX-License-Identifier: GPL-3.0-only
"""Expose the normal English window title in the exact Sound of Drop Steam script."""

import ast
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import _frame
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, symbol


FORMAT_ID = "vn_renpy_container:sound-drop-english-window-title"
CONFIG = {"variant": "steam-en-383460-window-caption-v1"}
UNIT_KEY = "english-window-title"
DIALECT = "rpyc-7.1.1.929-unlocked-literals-v1"
ROUTES = ("default", "default_trial", "english", "english_trial", "french", "french_trial", "russian", "russian_trial")
ACTOR_MARKER = "ScriptNeko actor projection"
IMMUTABLE = (
    "64aaf6ef1715d6a1510425ba80a69256dc60f3bd52ce03839c890068b884a012",
    "d188270cf63916bf8aa4d16b1b030b9f4d5ea731ba9fbfc178aa4812451f9691",
    "5236b70dc1c5c4d624a8594493e04d398228e9d699db2ef4a855940bb0f29673",
    "cccfdd278b24800c2d50a9c098d6aa8658d242d8c980660f98f0f2e06a0bb25c",
    "02441e969219ea729b2940b8205ba1988438631ce27bafe4a0c638a0a3bc09a2",
)


@dataclass(frozen=True)
class TitleSpan:
    node: int
    start: int
    stop: int
    program: bytes
    begin: int
    end: int


def slot(frame):
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True, ascii_int=True)
    bindings = (attrs(graph, index) for index in range(len(graph.nodes)) if symbol(graph, index) == ("renpy.ast", "Define"))
    binding, = (row for row in bindings if graph.nodes[row["varname"][0]].value == "window_captions")
    code, _ = binding["code"]
    assert symbol(graph, code) == ("renpy.ast", "PyCode")
    _, expression, _, _ = graph.nodes[graph.nodes[code].state].children
    leaf = scalar(graph, expression)
    assert leaf is not None and symbol(graph, expression) == ("renpy.ast", "PyExpr") and len(graph.incoming[leaf]) == 1
    native = graph.nodes[leaf]
    dictionary = ast.parse(native.value, mode="eval").body
    assert isinstance(dictionary, ast.Dict)
    assert all(isinstance(key, ast.Constant) and type(key.value) is str for key in dictionary.keys)
    assert tuple(key.value for key in dictionary.keys) == ROUTES
    assert all(isinstance(value, ast.Constant) and type(value.value) is str for value in dictionary.values)
    title = dictionary.values[ROUTES.index("english")]
    program = native.value.encode("utf-8")
    assert title.lineno == title.end_lineno
    prefix = sum(map(len, program.splitlines(keepends=True)[:title.lineno - 1]))
    start, end = prefix + title.col_offset, prefix + title.end_col_offset
    assert ast.literal_eval(program[start:end].decode("utf-8")) == title.value
    return title.value, TitleSpan(leaf, native.start, native.stop, program, start, end)


def rewrite_title(frame, span, title):
    # ASCII escapes keep a Unicode literal valid under the game's Python 2 runtime.
    literal = ("u" + json.dumps(title, ensure_ascii=False)).encode("ascii", "backslashreplace")
    code = span.program[:span.begin] + literal + span.program[span.end:]
    assert frame.slot == 2 and frame.payload[span.start:span.start + 1] == b"X"
    payload = frame.payload[:span.start] + b"X" + pack("<I", len(code)) + code + frame.payload[span.stop:]
    active = compress(payload, 9)
    header = (b"RENPY RPC2" + pack("<III", 1, 46, len(frame.inactive))
              + pack("<III", 2, 46 + len(frame.inactive), len(active)) + bytes(12))
    return header + frame.inactive + active + frame.trailer


def actor_declaration(raw):
    checked = SoundDropEnglishWindowTitle().parse(raw, CONFIG)
    return rewrite_title(_frame(raw, DIALECT), checked.state, ACTOR_MARKER)


class SoundDropEnglishWindowTitle:
    api_version = 1
    format_id = FORMAT_ID
    version = "1.0.0"

    @staticmethod
    def validate(text):
        if (type(text) is not str or not text.strip() or len(text) > 200
                or any(not char.isprintable() for char in text)):
            raise FormatError("control", "Use a nonempty plain window title of at most 200 characters.")

    def parse(self, raw, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError("config", "Select the exact Sound of Drop English window title projection.")
        frame = _frame(raw, DIALECT)
        try:
            title, span = slot(frame)
        except (AssertionError, AttributeError, IndexError, KeyError, SyntaxError, ValueError) as error:
            raise FormatError("source_fingerprint", "The Sound of Drop window-title source differs.") from error
        immutable = (frame.payload[:span.start], frame.payload[span.stop:], frame.inactive, frame.trailer,
                     span.program[:span.begin] + span.program[span.end:])
        if tuple(sha256(value).hexdigest() for value in immutable) != IMMUTABLE:
            raise FormatError("source_fingerprint", "The Sound of Drop window-title source differs.")
        self.validate(title)
        return Document(FORMAT_ID, raw, (Unit(UNIT_KEY, title),), span)

    def render(self, document, translations, config):
        checked = self.parse(document.raw, config)
        if document != checked:
            raise FormatError("snapshot", "The Sound of Drop window-title document changed.")
        if not isinstance(translations, Mapping) or set(translations) - {UNIT_KEY}:
            raise FormatError("unknown_key", "Only the normal English window title can be edited.")
        title, = checked.units
        translated = translations.get(title.key, title.source)
        self.validate(translated)
        if translated == title.source:
            return checked.raw
        output = rewrite_title(_frame(checked.raw, DIALECT), checked.state, translated)
        if self.parse(output, config).units != (Unit(UNIT_KEY, translated),):
            raise FormatError("verification", "The Sound of Drop window title failed native readback.")
        return output
