# SPDX-License-Identifier: GPL-3.0-only
"""Read exact Fatal Twelve English character labels from local game declarations."""
import ast
from collections import Counter
from hashlib import sha256
import re
import unicodedata

from .compiled import _frame, _text_name
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, symbol
from scriptneko.sdk import FormatError


DIALECT = 'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5'
DECLARATION_PIN = 'a175b8a71da643688dceba74f76981b5890a0ebc5b5969e85367855674fa5337'
ENGLISH_PIN = 'cbe7adb2d12e3bf06b8494b19bf73576a44cdb29db231146fe92151ec5ae318d'
MAX_METADATA = 16 * 1024
IDENTIFIER = re.compile(r'[a-z_][a-z_0-9]*')


def fail(message):
    raise FormatError('speaker_metadata', message)


def graph(raw, pin, cancellation):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_METADATA or sha256(raw).hexdigest() != pin:
        fail('Character declaration differs from the original source member')
    return parse_graph(_frame(raw, DIALECT).payload, cancellation, symbolic_items=True)


def node_text(source, index):
    return _text_name(source.nodes[index])


def display_name(source, index):
    definition = attrs(source, index)
    if not definition or not {'code', 'store', 'varname'} <= definition.keys():
        fail('Expected a complete authored character declaration')
    alias = node_text(source, definition['varname'][0])
    if not alias or len(alias) > 64 or IDENTIFIER.fullmatch(alias) is None or node_text(source, definition['store'][0]) != 'store':
        fail('Character alias or namespace changed')
    code = definition['code'][0]
    state_id = source.nodes[code].state
    if state_id is None or symbol(source, code) != ('renpy.ast', 'PyCode'):
        fail('Expected the authored Character expression')
    state = source.nodes[state_id]
    if state.kind != 'tuple' or len(state.children) != 4:
        fail('Expected the fixed Character expression shape')
    leaf = scalar(source, state.children[1])
    expression = node_text(source, leaf) if leaf is not None else None
    if not expression or len(expression) > 4096:
        fail('Character expression exceeds its fixed local bounds')
    try:
        call = ast.parse(expression, mode='eval').body
    except (SyntaxError, ValueError) as error:
        raise FormatError('speaker_metadata', 'Character expression is invalid') from error
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != 'Character' or call.args:
        fail('Expected a literal Character call using keyword arguments')
    fields = {field.arg: field.value for field in call.keywords}
    if None in fields or len(fields) != len(call.keywords) or 'dynamic' in fields:
        fail('Character declaration uses unsupported dynamic arguments')
    name = fields.get('name')
    if name is None or isinstance(name, ast.Constant) and name.value is None:
        return alias, None
    if (not isinstance(name, ast.Call) or not isinstance(name.func, ast.Name) or name.func.id != '_'
            or len(name.args) != 1 or name.keywords or not isinstance(name.args[0], ast.Constant)
            or type(name.args[0].value) is not str):
        fail('Character declaration requires a literal localized label')
    return alias, name.args[0].value


def authored_names(declaration, cancellation):
    declarations = graph(declaration, DECLARATION_PIN, cancellation)
    names = {}
    definitions = 0
    for index in range(len(declarations.nodes)):
        if symbol(declarations, index) == ('renpy.ast', 'Define'):
            definitions += 1
            alias, text = display_name(declarations, index)
            if alias in names:
                fail('Duplicate authored character alias')
            names[alias] = text
    if definitions != 73:
        fail('Character declaration count differs from the exact source')
    return {alias: label for alias, label in names.items() if label is not None}


def english_names(declaration, english, cancellation):
    names = authored_names(declaration, cancellation)
    localization = graph(english, ENGLISH_PIN, cancellation)
    translations = {}
    for index in range(len(localization.nodes)):
        if symbol(localization, index) == ('renpy.ast', 'TranslateString'):
            row = attrs(localization, index)
            if not row or not {'language', 'old', 'new'} <= row.keys() or node_text(localization, row['language'][0]) != 'english':
                fail('Expected a localized English character label')
            old, new = (node_text(localization, row[name][0]) for name in ('old', 'new'))
            if old in translations or not new or len(new) > 80 or any(unicodedata.category(char).startswith('C') for char in new):
                fail('English character label is ambiguous or outside its bounds')
            translations[old] = new
    return distinguish({alias: translations[text] for alias, text in names.items() if text in translations})


def distinguish(labels):
    duplicate_labels = Counter(label.casefold() for label in labels.values())
    return {alias: f'{label} [{alias}]' if duplicate_labels[label.casefold()] > 1 else label
            for alias, label in labels.items()}
