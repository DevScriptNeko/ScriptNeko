# SPDX-License-Identifier: GPL-3.0-only
"""Minimal inert graph access for the isolated Sound of Drop provider."""
from .compiled import _attributes, _dictionary


def symbol(graph,index):
    node=graph.nodes[index]
    return graph.nodes[node.children[0]].value if node.kind=='newobj' and node.children else None


def attrs(graph,index):
    node=graph.nodes[index]
    if node.state is None:
        return None
    direct=_dictionary(graph,node.state,{})
    if direct is not None:
        return direct
    indirect=_attributes(graph,index,{})
    return indirect[1] if indirect is not None else None


def scalar(graph,index):
    node=graph.nodes[index]
    if node.kind=='unicode':
        return index
    if symbol(graph,index)!=('renpy.ast','PyExpr'):
        return None
    args=graph.nodes[node.children[1]]
    if args.kind=='tuple' and len(args.children)==3 and graph.nodes[args.children[0]].kind=='unicode':
        return args.children[0]
    return None
