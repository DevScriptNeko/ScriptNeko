# SPDX-License-Identifier: GPL-3.0-only
"""Qualified native Starnova save/load empty-slot literals."""

import ast

from scriptneko.sdk import FormatError
from .compiled_ui import structural_owner, symbol


NODES = (6000, 7568)


def empty_slot_literal(source):
    try:
        statements = ast.parse(source, mode="exec").body
    except (SyntaxError, ValueError, RecursionError):
        return None
    if len(statements) != 1 or not isinstance(statements[0], ast.Assign):
        return None
    assignment = statements[0]
    expression = assignment.value
    if ([ast.unparse(t) for t in assignment.targets] != ["description"]
            or not isinstance(expression, ast.BinOp) or not isinstance(expression.op, ast.Mod)
            or not isinstance(expression.left, ast.Constant) or expression.left.value != "% 2s. %s\n%s"
            or not isinstance(expression.right, ast.Tuple) or len(expression.right.elts) != 3):
        return None
    slot, time, name = expression.right.elts
    if (ast.unparse(slot) != "FileSlotName(i, 16)" or ast.unparse(name) != "FileSaveName(i)"
            or not isinstance(time, ast.Call) or ast.unparse(time.func) != "FileTime"
            or [ast.unparse(arg) for arg in time.args] != ["i"] or [kw.arg for kw in time.keywords] != ["empty"]):
        return None
    call = time.keywords[0].value
    if not isinstance(call, ast.Call) or ast.unparse(call.func) != "_" or call.keywords or len(call.args) != 1:
        return None
    literal = call.args[0]
    if isinstance(literal, ast.Constant) and type(literal.value) is str and literal.lineno == literal.end_lineno:
        return literal
    return None


def save_slot_fields(graph):
    def require(value):
        if not value:
            raise FormatError("source_fingerprint", "The exact Starnova save-slot holder is absent.")

    slots = []
    require(len(graph.nodes) > max(NODES))
    for index in NODES:
        leaf = graph.nodes[index]
        require(leaf.kind == "unicode" and len(graph.incoming[index]) == 1 and empty_slot_literal(leaf.value))
        entry, position = graph.incoming[index][0]
        require(position == 1 and len(graph.incoming[entry]) == 1)
        wrapper, state_slot = graph.incoming[entry][0]
        require(state_slot == -1 and symbol(graph, wrapper) == ("renpy.ast", "PyCode")
                and len(graph.incoming[wrapper]) == 1)
        state, _ = graph.incoming[wrapper][0]
        require(len(graph.incoming[state]) == 1)
        owner, state_slot = graph.incoming[state][0]
        require(state_slot == -1 and symbol(graph, owner) == ("renpy.sl2.slast", "SLPython")
                and structural_owner(graph, owner))
        slots.append((index, "starnova-empty-slot", wrapper))
    return slots
