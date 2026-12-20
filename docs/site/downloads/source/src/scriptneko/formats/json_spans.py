"""Strict inert JSON with immutable native spans and bounded Unicode storage.

Numeric literals remain their exact source text: parsing never evaluates or
converts arbitrarily large integers, exponents or nonfinite numbers. Offsets
are Python string indexes into the exact input, including its whitespace.
"""
from dataclasses import dataclass
from json.decoder import scanstring
import re
from types import MappingProxyType

from .contracts import FormatError


MAX_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 128
MAX_NODES = 500_000
MAX_STRING_BYTES = 16 * 1024 * 1024
MAX_KEY_BYTES = 64 * 1024
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


@dataclass(frozen=True)
class JsonNode:
    kind: str
    value: object
    start: int
    end: int


def _error(message, code="json"):
    raise FormatError(code, message)


def _utf8_size(text, limit):
    if len(text) > limit:
        _error("JSON Unicode text exceeds its byte budget", "limit")
    size = 0
    try:
        # Avoid creating an additional 256 MiB encoding merely to reject a
        # 64-million-character input consisting of four-byte code points.
        for offset in range(0, len(text), 65536):
            size += len(text[offset:offset + 65536].encode("utf-8", "strict"))
            if size > limit:
                _error("JSON Unicode text exceeds its byte budget", "limit")
    except UnicodeError as error:
        raise FormatError("json", "JSON strings require valid Unicode without unpaired surrogates") from error
    return size


class _Reader:
    def __init__(self, text):
        self.text, self.at, self.nodes, self.string_bytes = text, 0, 0, 0

    def budget(self, depth):
        self.nodes += 1
        if depth > MAX_DEPTH or self.nodes > MAX_NODES:
            _error("JSON exceeds its depth or structural budget", "limit")

    def whitespace(self):
        while self.at < len(self.text) and self.text[self.at] in " \t\r\n":
            self.at += 1

    def string(self, *, key=False):
        start = self.at
        try:
            value, self.at = scanstring(self.text, self.at + 1, True)
        except ValueError as error:
            raise FormatError("json", "JSON strings require complete quoted literals and valid escapes") from error
        self.string_bytes += _utf8_size(value, MAX_KEY_BYTES if key else MAX_STRING_BYTES)
        if self.string_bytes > MAX_BYTES:
            _error("Decoded JSON strings exceed their aggregate byte budget", "limit")
        return JsonNode("string", value, start, self.at)

    def value(self, depth=0):
        self.budget(depth)
        self.whitespace()
        start = self.at
        char = self.text[self.at:self.at + 1]
        if char == '"':
            return self.string()
        if char in ("{", "["):
            self.at += 1
            values = {} if char == "{" else []
            end = "}" if char == "{" else "]"
            self.whitespace()
            if self.text[self.at:self.at + 1] == end:
                self.at += 1
                return JsonNode("object" if char == "{" else "array", MappingProxyType(values) if char == "{" else tuple(values), start, self.at)
            while True:
                self.whitespace()
                if char == "{":
                    if self.text[self.at:self.at + 1] != '"':
                        _error("JSON object keys must be quoted strings")
                    self.budget(depth + 1)
                    key = self.string(key=True).value
                    if key in values:
                        _error("Duplicate JSON object keys are ambiguous and unsupported")
                    self.whitespace()
                    if self.text[self.at:self.at + 1] != ":":
                        _error("JSON object key requires a colon")
                    self.at += 1
                    values[key] = self.value(depth + 1)
                else:
                    values.append(self.value(depth + 1))
                self.whitespace()
                token = self.text[self.at:self.at + 1]
                self.at += 1
                if token == end:
                    return JsonNode("object" if char == "{" else "array", MappingProxyType(values) if char == "{" else tuple(values), start, self.at)
                if token != ",":
                    _error("JSON collection is truncated or lacks a comma")
        for token, kind, value in (("true", "boolean", True), ("false", "boolean", False), ("null", "null", None)):
            if self.text.startswith(token, self.at):
                self.at += len(token)
                return JsonNode(kind, value, start, self.at)
        match = NUMBER.match(self.text, self.at)
        if match:
            self.at = match.end()
            return JsonNode("number", match[0], start, self.at)
        _error("Unexpected JSON token; executable expressions are not JSON data")


def parse_json_spans(text):
    """Parse one strict JSON value; strings/objects/arrays retain native spans.

    Input is immutable Unicode with at most 64 MiB of UTF-8. Individual decoded
    strings are limited to 16 MiB, keys to 64 KiB, aggregate strings to 64 MiB,
    nesting to 128 and nodes (including keys) to 500,000. Objects and arrays are
    immutable. Number values are exact lexical strings; booleans/null are native
    True/False/None. Duplicate keys, trailing data and invalid Unicode fail.
    """
    if type(text) is not str:
        _error("JSON span parsing requires immutable Unicode input", "contract")
    _utf8_size(text, MAX_BYTES)
    reader = _Reader(text)
    node = reader.value()
    reader.whitespace()
    if reader.at != len(text):
        _error("Trailing executable expressions or data after the JSON value")
    return node


def json_field(node, name):
    """Return an object child, or None for a missing field/non-object node."""
    if type(name) is not str:
        _error("JSON field selection requires a literal string name", "contract")
    return node.value.get(name) if type(node) is JsonNode and node.kind == "object" else None


def json_literal(node):
    """Return a literal Unicode string, or None for a non-string/missing node."""
    return node.value if type(node) is JsonNode and node.kind == "string" else None
