"""Portable hand-written Python 2 wire fixtures, never pickled game classes."""
from dataclasses import dataclass
import struct
import zlib


@dataclass
class Object:
    name: str
    state: object


@dataclass
class Raw:
    encoded: bytes


def unicode_text(value):
    raw = value.encode("utf-8")
    return b"X" + struct.pack("<I", len(raw)) + raw


def byte_text(value):
    return b"T" + struct.pack("<I", len(value)) + value


def wire_value(value):
    if isinstance(value, Raw):
        return value.encoded
    if isinstance(value, Object):
        return b"crenpy.ast\n" + value.name.encode("ascii") + b"\n)\x81" + wire_value(value.state) + b"b"
    if value is None:
        return b"N"
    if type(value) is bool:
        return b"\x88" if value else b"\x89"
    if type(value) is int:
        return b"J" + struct.pack("<i", value)
    if isinstance(value, str):
        return unicode_text(value)
    if isinstance(value, bytes):
        return byte_text(value)
    if isinstance(value, list):
        return b"](" + b"".join(map(wire_value, value)) + b"e"
    if isinstance(value, tuple):
        return b"(" + b"".join(map(wire_value, value)) + b"t"
    if isinstance(value, dict):
        return b"}(" + b"".join(wire_value(k) + wire_value(v) for k, v in value.items()) + b"u"
    raise TypeError(value)


def ast_node(name, line, **fields):
    return Object(name, (None, {b"filename": "fixture.rpy", b"linenumber": line,
                               b"name": ("fixture", 17, line), b"next": None,
                               **{key.encode("ascii"): value for key, value in fields.items()}}))


def rpyc_fixture(*, says=(("Alice", "Hello {i}there{/i}."), (None, "A narrator line.")),
                 menu=("Stay", "Leave"), ui_source=None, language="en", opaque_code="opaque_marker = 17\n",
                 trailer=b"0123456789abcdef"):
    nodes = [ast_node("Say", i + 1, who=speaker, what=text, with_=None, interact=True, attributes=None)
             for i, (speaker, text) in enumerate(says)]
    if menu:
        nodes.append(ast_node("Menu", 20, items=[(text, "True", []) for text in menu], set=None, with_=None))
    sources = [opaque_code] if opaque_code is not None else []
    if ui_source is not None:
        sources.append(ui_source)
    for i, source in enumerate(sources):
        code = Object("PyCode", (1, source, ("fixture.rpy", 40 + i, 12345), "exec"))
        nodes.append(ast_node("Python", 40 + i, code=code, hide=False, store=b"store"))
    pickle = b"\x80\x02" + wire_value(({b"version": 5003000, b"key": b"unlocked"}, nodes)) + b"."
    return zlib.compress(pickle, 6) + trailer
