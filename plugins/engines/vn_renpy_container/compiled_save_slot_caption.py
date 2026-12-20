# SPDX-License-Identifier: GPL-3.0-only
"""Edition-scoped Ren'Py 6.99 save-slot caption ownership proof.

These node ordinals refer to Cinderella Phenomenon's pinned screens script.
The graph shape and roles are revalidated on each original and exported file.
Only the display caption is mutable. The caller preserves all other bytes.
"""
import ast

from scriptneko.sdk import FormatError
from .compiled import MAX_LITERAL, _text_name
from .compiled_ui import direct_string, exclusive_attrs, scalar, structural_owner, symbol


PAYLOAD_NODE = 9860
DISPLAY_NODE = 10154
BUTTON_NODE = 9698


def need(check, message):
    if not check:
        raise FormatError("cinderella-save-caption", message)


def sole_parent(g, node, position):
    edges = g.incoming[node]
    need(len(edges) == 1 and edges[0][1] == position, "Expected exclusive native graph edge")
    return edges[0][0]


def caption_field(g):
    leaf = PAYLOAD_NODE
    need(len(g.nodes) > DISPLAY_NODE and g.nodes[leaf].kind == "unicode", "Save caption source node differs")
    arguments = sole_parent(g, leaf, 0)
    expression = sole_parent(g, arguments, 1)
    need(symbol(g, expression) == ("renpy.ast", "PyExpr"), "Expected native PyExpr")
    owners = dict((pos, node) for node, pos in g.incoming[expression])
    need(set(owners) == {1, 2} and len(g.incoming[expression]) == 2, "Expected PyExpr and location mirror")
    state_id, loc_id = owners[1], owners[2]
    state = g.nodes[state_id]
    need(state.kind == "tuple" and len(state.children) == 4 and state.children[1:3] == [expression, loc_id]
         and g.nodes[state.children[0]].value == 1 and _text_name(g.nodes[state.children[3]]) == "exec",
         "Unexpected native screen program")
    location = g.nodes[loc_id]
    need(location.kind == "tuple" and len(location.children) == 4 and location.children[2] == expression
         and sole_parent(g, loc_id, 2) == state_id, "Unexpected location owner")
    code = sole_parent(g, state_id, -1)
    need(symbol(g, code) == ("renpy.ast", "PyCode"), "Expected native PyCode")
    dictionary = sole_parent(g, code, 3)
    block = sole_parent(g, dictionary, -1)
    need(symbol(g, block) == ("renpy.sl2.slast", "SLPython") and structural_owner(g, block),
         "Unexpected executable screen node")
    block_attrs = exclusive_attrs(g, block)
    button_attrs = exclusive_attrs(g, BUTTON_NODE)
    need(block_attrs is not None and block_attrs[1]["code"] == (code, 3)
         and button_attrs is not None and "children" in button_attrs[1], "Screen owner differs")
    children_id, children_position = button_attrs[1]["children"]
    need(g.nodes[children_id].kind == "list" and sole_parent(g, children_id, children_position) == button_attrs[0],
         "Save button child list is shared")
    button_children = g.nodes[children_id].children
    need(sole_parent(g, block, 1) == children_id, "Save caption owner is shared")
    need(len(button_children) > 1 and button_children[1] == block and structural_owner(g, BUTTON_NODE),
         "Save caption no longer belongs to the expected button")

    display = exclusive_attrs(g, DISPLAY_NODE)
    need(display is not None and structural_owner(g, DISPLAY_NODE), "Caption consumer differs")
    columns = display[1]
    expected_display = g.nodes[columns["displayable"][0]]
    need(expected_display.kind == "global" and expected_display.value == ("renpy.text.text", "Text"),
         "Caption consumer is not direct text")
    pos = columns["positional"][0]
    need(sole_parent(g, pos, columns["positional"][1]) == display[0] and len(g.nodes[pos].children) == 1,
         "Caption consumer positional owner differs")
    observer = g.nodes[pos].children[0]
    need(sole_parent(g, observer, 0) == pos and scalar(g, observer) is not None, "Caption consumer source differs")
    consumer = g.nodes[scalar(g, observer)].value
    need(consumer in ('"[file_date]"', "'[file_date]'"), "Caption result is no longer displayed")
    variable_refs = [i for i, node in enumerate(g.nodes) if i != leaf
                     and ((node.kind == "unicode" and "file_date" in node.value)
                          or (node.kind == "bytes" and b"file_date" in node.value))]
    need(variable_refs == [scalar(g, observer)], "Caption variable acquired other uses")

    source = g.nodes[leaf].value
    need(len(source) <= MAX_LITERAL and "\n" not in source, "Unexpected native caption expression dimensions")
    literal = empty_caption(source)
    need(literal is not None, "Expected exact FileTime caption argument role")
    return leaf, expression


def empty_caption(source):
    try:
        grammar = ast.parse(source, mode="exec")
    except (SyntaxError, ValueError, RecursionError):
        return None
    if len(grammar.body) != 1 or not isinstance(grammar.body[0], ast.Assign):
        return None
    assignment = grammar.body[0]
    call = assignment.value
    if not (len(assignment.targets) == 1 and isinstance(assignment.targets[0], ast.Name)
         and assignment.targets[0].id == "file_date"
         and isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "FileTime"
         and len(call.args) == 1 and isinstance(call.args[0], ast.Name) and call.args[0].id == "slot"
         and [entry.arg for entry in call.keywords] == ["format", "empty"]
         ):
        return None
    if not isinstance(call.keywords[0].value, ast.Constant) or call.keywords[0].value.value != "%m-%d-%y":
        return None
    literal = direct_string(call.keywords[1].value)
    return literal if literal is not None and literal.lineno == literal.end_lineno == 1 else None

