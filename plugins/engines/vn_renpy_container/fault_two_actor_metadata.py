# SPDX-License-Identifier: GPL-3.0-only
"""Literal source character definitions for the exact fault application."""
import ast
from hashlib import sha256
import unicodedata

from .compiled import _frame, _text_name, CANDIDATE_RPC2_VARIANT
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, symbol
from .fatal_twelve_actor_names import distinguish
from scriptneko.sdk import FormatError


PIN = '906d41628b9f16dfa5845a739669a7f13c1d0455704dcaaa84fe6bc82f8ed8c2'
DECLARATION_SIZE = 17426


def fail():
    raise FormatError('speaker_metadata', 'Expected the exact original fault character declarations')


def character_name(node):
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != 'Character':
        fail()
    fields = {kw.arg: kw.value for kw in node.keywords}
    if None in fields or 'dynamic' in fields or len(fields) != len(node.keywords) or len(node.args) > 1:
        fail()
    value = node.args[0] if node.args else fields.get('name')
    if isinstance(value, ast.Constant) and value.value is None:
        return None
    if (not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name) or value.func.id != '_'
            or value.keywords or len(value.args) != 1 or not isinstance(value.args[0], ast.Constant)):
        fail()
    text = value.args[0].value
    if type(text) is not str or not 1 <= len(text) <= 80 or any(unicodedata.category(char).startswith('C') for char in text):
        fail()
    return text


def two_names(raw, cancellation=None):
    if type(raw) is not bytes or len(raw) != DECLARATION_SIZE or sha256(raw).hexdigest() != PIN:
        fail()
    graph = parse_graph(_frame(raw, CANDIDATE_RPC2_VARIANT).payload, cancellation)
    labels = {}
    controls = set()
    conflicting = set()
    count = 0
    for index in range(len(graph.nodes)):
        if symbol(graph, index) != ('renpy.ast', 'Define'):
            continue
        fields = attrs(graph, index)
        if not fields or set(fields) != {'code', 'name', 'varname', 'filename', 'linenumber', 'next', 'store'}:
            fail()
        alias = _text_name(graph.nodes[fields['varname'][0]])
        code = fields['code'][0]
        state_id = graph.nodes[code].state
        if (not alias or not alias.isascii() or not alias.isidentifier() or state_id is None
                or symbol(graph, code) != ('renpy.ast','PyCode') or _text_name(graph.nodes[fields['store'][0]]) != 'store'):
            fail()
        state = graph.nodes[state_id]
        if state.kind != 'tuple' or len(state.children) != 4:
            fail()
        leaf = scalar(graph, state.children[1])
        source = _text_name(graph.nodes[leaf]) if leaf is not None else None
        if not source or len(source) > 4096:
            fail()
        try:
            expression = ast.parse(source, mode='eval').body
            if isinstance(expression, ast.Name) and expression.id == 'pcenter' and alias in {'pcenter2','pcenter3','pcenter4','pcenter5','pcenter6'}:
                label = None
            else:
                label = character_name(expression)
        except (SyntaxError, ValueError, RecursionError) as error:
            raise FormatError('speaker_metadata','Invalid authored fault Character expression') from error
        count += 1
        if label is None:
            controls.add(alias)
            continue
        if alias in labels and label != labels[alias]:
            conflicting.add(alias)
        labels.setdefault(alias,label)
    if count != 112 or len(labels) != 103 or controls != {'narrator','pcenter','pcenter2','pcenter3','pcenter4','pcenter5','pcenter6'} or conflicting != {'clerk'}:
        fail()
    return distinguish({alias: label for alias,label in labels.items() if alias not in conflicting})
