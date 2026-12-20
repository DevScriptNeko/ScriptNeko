"""Owned read-only Marshal records; no Ruby VM or native game bytes."""

from struct import pack
import pytest

from plugins.vn_oneshot_po import marshal_data as native
from scriptneko.sdk import Cancellation, PluginError


def integer(value):
    if value == 0:
        return b"\0"
    if 0 < value < 123:
        return bytes((value + 5,))
    if -124 < value < 0:
        return bytes(((value - 5) & 255,))
    if value > 0:
        width = (value.bit_length() + 7) // 8
        return bytes((width,)) + value.to_bytes(width, "little")
    width = next(n for n in range(1, 5) if -(1 << (8 * n)) <= value)
    return bytes((256 - width,)) + (value + (1 << (8 * width))).to_bytes(
        width, "little"
    )


def sym(value):
    raw = value.encode()
    return b":" + integer(len(raw)) + raw


def string(value):
    raw = value.encode()
    return b'"' + integer(len(raw)) + raw


def obj(name, fields):
    return (
        b"o"
        + sym(name)
        + integer(len(fields))
        + b"".join(sym(k) + v for k, v in fields)
    )


def array(values):
    return b"[" + integer(len(values)) + b"".join(values)


def command(code, text):
    return obj(
        "RPG::EventCommand",
        [("@code", b"i" + integer(code)), ("@parameters", array([string(text)]))],
    )


@pytest.mark.parametrize(
    "value", [0, 1, 122, 123, 255, 65535, -1, -123, -124, -255, -65535]
)
def test_signed_native_fixnums(value):
    assert native.parse(b"\4\10i" + integer(value)) == value


def test_object_links_cycles_symbols_and_passive_unknown_objects():
    result = native.parse(b"\4\10" + array([string("Owned"), b"@" + integer(1)]))
    assert result.value[0] is result.value[1]
    cycle = native.parse(b"\4\10" + array([b"@\0"]))
    assert cycle.value[0] is cycle
    symbols = native.parse(b"\4\10" + array([sym("Owned"), b";\0"]))
    assert symbols.value == ["Owned", "Owned"]
    inert = native.parse(
        b"\4\10" + obj("Kernel", [("@code", string("Never executed"))])
    )
    assert inert.kind == "object" and inert.value == "Kernel"


def test_map_common_event_and_native_database_roles():
    page = obj(
        "RPG::Event::Page",
        [
            (
                "@list",
                array(
                    [
                        command(101, " @owned_face Owned line "),
                        command(401, "  Owned continuation "),
                    ]
                ),
            )
        ],
    )
    event = obj("RPG::Event", [("@pages", array([page]))])
    root = obj("RPG::Map", [("@events", b"{" + integer(1) + b"i" + integer(7) + event)])
    values = native.message_values(native.parse(b"\4\10" + root))
    assert [(v[-2], v[-1]) for v in values] == [
        (101, "@owned_face Owned line"),
        (401, "  Owned continuation"),
    ]
    common = obj(
        "RPG::CommonEvent",
        [
            ("@id", b"i" + integer(3)),
            ("@list", array([command(101, "Owned common event")])),
        ],
    )
    values = native.message_values(native.parse(b"\4\10" + array([b"0", common])))
    assert len(values) == 1 and values[0][0:2] == (3, -1)
    actor = obj("RPG::Actor", [("@name", string("Owned actor"))])
    assert native.database_values(
        native.parse(b"\4\10" + array([b"0", actor])), "Actors.rxdata"
    ) == (
        (1, "@name", "Owned actor"),
    )


@pytest.mark.parametrize(
    "raw",
    [
        b"\4\7[\0",
        b"\4\10@\0",
        b"\4\10;\0",
        b"\4\10[\4\xff\xff\xff\x7f",
        b'\4\10"\xff\x84',
        b"\4\10" + obj("Owned", []) + b"junk",
        b"\4\10u" + sym("Kernel") + integer(0),
    ],
)
def test_malformed_forward_unknown_userloader_and_unbounded_records_refused(raw):
    with pytest.raises(native.MarshalError):
        native.parse(raw)


def test_depth_and_cancellation_are_bounded():
    with pytest.raises(native.MarshalError):
        native.parse(b"\4\10" + b"[\6" * (native.MAX_DEPTH + 2) + b"0")
    with pytest.raises(PluginError):
        native.parse(b"\4\10" + array([b"0"] * 1200), Cancellation(lambda: True))
