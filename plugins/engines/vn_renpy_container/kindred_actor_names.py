# SPDX-License-Identifier: GPL-3.0-only
"""Read named character declarations from the pinned local Kindred Spirits asset."""
import ast
from hashlib import sha256

from .compiled import _frame, _text_name
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, symbol
from scriptneko.sdk import FormatError


DIALECT = 'rpyc-7.1.3.1092-unlocked-python-percent-speakers-v3'
DECLARATION = 'defines/characters.rpyc'
DECLARATION_PIN = '10974a9bd8b89064be0947c2fe6d0118f985ddca3e9944f58d26f96a7027834d'
MAX_DECLARATION = 8192


def fail(message):
    raise FormatError('speaker_metadata', message)


def authored_names(raw, cancellation):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_DECLARATION or sha256(raw).hexdigest() != DECLARATION_PIN:
        fail('Kindred Spirits character declarations differ from the verified local member')
    graph = parse_graph(_frame(raw, DIALECT).payload, cancellation, symbolic_items=True)
    labels = {}
    for key in range(len(graph.nodes)):
        if symbol(graph, key) != ('renpy.ast', 'Define'):
            continue
        fields = attrs(graph, key)
        if not {'varname', 'store', 'code'} <= fields.keys():
            fail('Incomplete local character declaration')
        why = fields['code'][0]
        if symbol(graph, why) != ('renpy.ast', 'PyCode') or graph.nodes[why].state is None:
            fail('Local character expression has an unsupported representation')
        code = graph.nodes[graph.nodes[why].state]
        if code.kind != 'tuple' or len(code.children) != 4:
            fail('Local character expression payload has an unsupported representation')
        leaf = scalar(graph, code.children[1])
        source = _text_name(graph.nodes[leaf]) if leaf is not None else None
        if not source or len(source) > 1024:
            fail('Local character expression exceeds its bounds')
        call = ast.parse(source, mode='eval').body
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != 'ADVCharacter':
            continue
        if call.args:
            fail('Expected a keyword-only ADVCharacter expression')
        args = {arg.arg: arg.value for arg in call.keywords}
        if 'name' not in args:
            continue
        name, kind = args['name'], args.get('kind')
        store, alias = (_text_name(graph.nodes[fields[field][0]]) for field in ('store', 'varname'))
        if (store != 'store' or not alias or not alias.isidentifier() or alias in labels or len(alias) > 64
                or None in args or 'dynamic' in args or len(args) != len(call.keywords)
                or not isinstance(kind, ast.Name) or kind.id != 'ks_adv'
                or not isinstance(name, ast.Constant) or type(name.value) is not str or len(name.value) > 80
                or any(ord(c) < 32 or c in '[{' for c in name.value)):
            fail('Local character declaration is not an admitted static main-store label')
        labels[alias] = name.value
    if len(labels) != 20 or sum(bool(name) for name in labels.values()) != 18:
        fail('Local character declaration table differs from the verified source')
    return labels
