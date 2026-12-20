# SPDX-License-Identifier: GPL-3.0-only
"""Encode one fixed, locally authored Ren'Py 8.3 display hook, without loading pickle."""

import ast
from hashlib import md5
from pickletools import genops
from struct import pack
import zlib

from .amrilato_dictionary_wire import SCRIPT_VERSION, graph_for
from .compiled import TRANSLATE_SAY_VARIANT, _frame
from .compiled_ui import symbol
from .distant_default_table import (
    ALLOWED_OPCODES, ast_fields, pickle_dict, pickle_leaf, pickle_list, pickle_node, value_of,
)
from .amrilato_practice_matching import PracticeAliases

TARGET = "scriptneko_amrilato_practice_display_en.rpyc"
SCRIPT = "game/" + TARGET.removesuffix("c")
PRIORITY = 999
MAX_BYTES = 512 * 1024
DEFINE_PIN = "cca93c296b3b6339ff63f564ac3adf4af6f7340099dede0008d1e40f8dc1771d"
CORE = {"name", "filename", "linenumber", "next"}
NATIVE_CLASSES = {("renpy.ast", kind) for kind in ("Init", "Python", "PyCode", "Return")}

# This is ScriptNeko-authored code. It manipulates display output only. Runtime
# never loads the template from a user-selected source file or a native program.
HOOK = '''
def _sn_install(rows, define_size, define_digest):
    import re
    from hashlib import sha256
    from renpy import config, game, loader, store
    existing = config.say_menu_text_filter
    if not callable(existing) or existing is not getattr(store, "v_check", None):
        return
    try:
        with loader.load("01define.rpyc", tl=False) as source:
            native = source.read(define_size + 1)
    except OSError:
        return
    if len(native) != define_size or sha256(native).hexdigest() != define_digest:
        return
    markers = re.compile(r"<[A-Za-z0-9_ ]{1,128}>")
    by_length = {}
    for length, digest, start, end, value in rows:
        by_length.setdefault(length, {})[digest] = (start, end, value)
    lookup_by_length = sorted(by_length.items(), reverse=True)

    def _sn_practice_display(raw):
        display = existing(raw)
        if (game.preferences.language is not None or type(raw) is not str or type(display) is not str
                or len(raw) > 65536 or len(display) > 65536 or display.count("{") > 1024
                or "{" not in display or not markers.search(raw)):
            return display
        pieces = []
        written = 0
        cursor = display.find("{")
        while cursor != -1:
            for length, lookup in lookup_by_length:
                limit = cursor + length
                if limit > len(display):
                    continue
                fragment = display[cursor:limit]
                if fragment in raw:
                    continue
                change = lookup.get(sha256(fragment.encode("utf-8")).hexdigest())
                if change is None:
                    continue
                begin, end, wording = change
                pieces.extend((display[written:cursor + begin], wording, display[cursor + end:limit]))
                written = limit
                cursor = limit - 1
                break
            cursor = display.find("{", cursor + 1)
        return "".join((*pieces, display[written:]))

    config.say_menu_text_filter = _sn_practice_display

_sn_install(_sn_rows, _sn_size, _sn_digest)
'''


def require(condition, message):
    if not condition:
        raise ValueError(message)


def py_source(records, define_size, define_pin, authored):
    PracticeAliases(records)
    require(records == tuple(sorted(records)) and len(records) <= 72, "Practice display rows exceed their exact scope")
    require(type(define_size) is int and 0 < define_size < 1024**2
            and type(define_pin) is str and len(define_pin) == 64
            and not set(define_pin) - set("0123456789abcdef"), "Invalid native definition fingerprint")
    require(type(authored) is tuple and len(authored) <= 36 and authored == tuple(sorted(authored))
            and all(type(key) is str and len(key) == 64 and not set(key) - set("0123456789abcdef")
                    and type(value) is str and 1 <= len(value) <= 4096 for key, value in authored),
            "Invalid authored alias metadata")
    require(len(dict(authored)) == len(authored), "Duplicate authored alias metadata")
    data = f"_sn_authored = {ascii(authored)}\n" if authored else ""
    return f"_sn_rows = {ascii(records)}\n{data}_sn_size = {define_size}\n_sn_digest = {define_pin!r}\n" + HOOK


def common(line, ordinal):
    return {name: pickle_leaf(value) for name, value in
            dict(name=(SCRIPT, 1, ordinal), filename=SCRIPT, linenumber=line, next=None).items()}


def build(records, define_size, define_pin=DEFINE_PIN, *, authored=()):
    source = py_source(records, define_size, define_pin, authored)
    code = b"crenpy.ast\nPyCode\n)\x81" + pickle_leaf((1, source, (SCRIPT, 2, 0), "hide", 3)) + b"b"
    stmt = b"crenpy.ast\nPython\n)\x81N" + pickle_dict({
        **common(2, 1), "hide": pickle_leaf(1), "store": pickle_leaf("store"), "code": code,
    }) + b"\x86b"
    declarations = pickle_node("Init", {**common(1, 0), "priority": pickle_leaf(PRIORITY), "block": pickle_list((stmt,))})
    finish = pickle_node("Return", {**common(3, 2), "expression": pickle_leaf(None)})
    metadata = pickle_dict({"version": pickle_leaf(SCRIPT_VERSION), "key": pickle_leaf("unlocked"),
                            "deferred_parse_errors": pickle_dict({})})
    raw = b"\x80\x02" + metadata + pickle_list((declarations, finish)) + b"\x86."
    require(len(raw) <= MAX_BYTES, "Encoded practice alias source exceeds its budget")
    slot = zlib.compress(raw, 9)
    return (b"RENPY RPC2" + pack("<III", 1, 46, len(slot)) + pack("<III", 2, 46 + len(slot), len(slot))
            + bytes(12) + slot + slot + md5(source.encode("utf-8"), usedforsecurity=False).digest())


def read_with_authored(raw, define_size, define_pin=DEFINE_PIN):
    require(type(raw) is bytes and len(raw) <= MAX_BYTES, "Invalid compiled practice alias size")
    frame = _frame(raw, TRANSLATE_SAY_VARIANT)
    require({op.name for op, _, _ in genops(frame.payload)} <= ALLOWED_OPCODES, "Unknown practice alias opcode")
    graph = graph_for(raw)
    require({node.value for node in graph.nodes if node.kind == "global"} == NATIVE_CLASSES,
            "Unexpected native practice alias statement")
    envelope = graph.nodes[graph.root]
    require(envelope.kind == "tuple" and len(envelope.children) == 2, "Invalid practice alias envelope")
    program = graph.nodes[envelope.children[1]]
    require(program.kind == "list" and len(program.children) == 2, "Invalid practice alias program")
    scope = ast_fields(graph, program.children[0], "Init", CORE | {"priority", "block"})
    block = graph.nodes[scope["block"]]
    require(block.kind == "list" and len(block.children) == 1, "Invalid practice alias init")
    fields = ast_fields(graph, block.children[0], "Python", CORE | {"hide", "store", "code"})
    code = graph.nodes[fields["code"]]
    require(symbol(graph, fields["code"]) == ("renpy.ast", "PyCode") and code.state is not None,
            "Invalid practice alias source")
    state = graph.nodes[code.state]
    require(state.kind == "tuple" and len(state.children) == 5, "Invalid practice alias source state")
    program_source = value_of(graph, state.children[1])
    require(type(program_source) is str and len(program_source) <= MAX_BYTES, "Invalid authored alias program")
    assignment, metadata, *_ = program_source.splitlines()
    name, separator, literal = assignment.partition(" = ")
    require(name == "_sn_rows" and separator, "Missing practice alias rows")
    # Only the first bounded literal assignment is parsed; native scripts are never executed.
    records = ast.literal_eval(literal)
    authored = ast.literal_eval(metadata.removeprefix("_sn_authored = ")) if metadata.startswith("_sn_authored = ") else ()
    require(build(records, define_size, define_pin, authored=authored) == raw, "The authored practice alias program is not exact")
    return records, authored


def read(raw, define_size, define_pin=DEFINE_PIN):
    return read_with_authored(raw, define_size, define_pin)[0]
