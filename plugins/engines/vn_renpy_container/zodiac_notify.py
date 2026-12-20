# SPDX-License-Identifier: GPL-3.0-only
"""Pin the two native Zodiac menu hotspot notifications by graph ownership."""
from scriptneko.sdk import FormatError
from .compiled import _text_name
from .compiled_ui import scalar, string_positions, structural_owner, symbol


def exact_notify_span(graph, owner, dictionary, attrs):
    def require(check):
        if not check:
            raise FormatError("zodiac-notify", "The exact native Zodiac hotspot action changed")

    display = graph.nodes[attrs["displayable"][0]]
    require(display.kind == "global" and display.value == ("renpy.ui", "_hotspot")
            and structural_owner(graph, owner))
    keywords, edge = attrs["keyword"]
    fields = graph.nodes[keywords]
    require(fields.kind == "list" and len(fields.children) == 1
            and graph.incoming[keywords] == [(dictionary, edge)])
    row_id, = fields.children
    row = graph.nodes[row_id]
    require(row.kind == "tuple" and len(row.children) == 2
            and graph.incoming[row_id] == [(keywords, 0)])
    name, expression = row.children
    require(_text_name(graph.nodes[name]) == "action"
            and symbol(graph, expression) == ("renpy.ast", "PyExpr")
            and graph.incoming[expression] == [(row_id, 1)])
    leaf = scalar(graph, expression)
    require(leaf is not None and len(string_positions(graph.nodes[leaf].value, "notify")) == 1)
    return leaf, "notify", expression
