# SPDX-License-Identifier: GPL-3.0-only
"""Verified inert Caffeine actions between Say and native extend."""

import ast
import re

from .arcade_continuation import field
from .arcade_flow import expression, safe_image, safe_transition
from .compiled import _text_name
from .compiled_ui import attrs, scalar, symbol


TRANSITIONS = frozenset({'dis', 'dism', 'fd'})
TRANSFORMS = frozenset({
    'alex_close_position', 'alex_outside_position', 'alice_left_position', 'alice_position',
    'constantine_park_position', 'constantine_right_position', 'eliza_center_position', 'eliza_fron_position',
    'eliza_position', 'joseph_sparkwood_position', 'mel_harbor_position', 'mel_int_position', 'mel_right_position',
    'oceane_front_position', 'sara_position', 'single_position', 'song_position',
    'argyle_left_position', 'richter_position', 'sophronia_single_position',
})
PROPERTIES = {'subpixel', 'xpos', 'ypos', 'xanchor', 'yanchor', 'zoom', 'rotate', 'alpha'}


def none(graph, node):
    return node is not None and graph.nodes[node].kind == 'none'


def number(node):
    return (isinstance(node, ast.Constant) and type(node.value) in (int, float, bool, str, type(None))
            or isinstance(node, ast.UnaryOp) and type(node.op) in (ast.USub, ast.UAdd) and number(node.operand))


def inert_expression(graph, node):
    source = _text_name(graph.nodes[node])
    if source is None:
        return number(expression(graph, node))
    try:
        return number(ast.parse(source, mode='eval').body)
    except (SyntaxError, ValueError):
        return False


def items(graph, node, key):
    child = field(graph, node, key)
    if child is None or graph.nodes[child].kind != 'list':
        return None
    return graph.nodes[child].children


def safe_atl(graph, root, depth=0):
    if depth > 8:
        return False
    name = symbol(graph, root)
    if name in (('renpy.atl', 'RawBlock'), ('renpy.atl', 'RawParallel')):
        children = items(graph, root, 'statements' if name[1] == 'RawBlock' else 'blocks')
        return children is not None and all(safe_atl(graph, child, depth + 1) for child in children)
    if name != ('renpy.atl', 'RawMultipurpose'):
        return False
    if (items(graph, root, 'expressions') not in ([], ())
            or items(graph, root, 'splines') not in ([], ())
            or not all(none(graph, field(graph, root, name)) for name in ('revolution', 'warp_function'))):
        return False
    warper = field(graph, root, 'warper')
    duration = field(graph, root, 'duration')
    if (warper is None or duration is None or not inert_expression(graph, duration)
            or not (none(graph, warper) or _text_name(graph.nodes[warper]) == 'linear')):
        return False
    properties = items(graph, root, 'properties')
    if properties is None:
        return False
    for pair in properties:
        node = graph.nodes[pair]
        if node.kind != 'tuple' or len(node.children) != 2:
            return False
        name, value = node.children
        if _text_name(graph.nodes[name]) not in PROPERTIES or not inert_expression(graph, value):
            return False
    return True


def visual(graph, statement, kind):
    spec_at = field(graph, statement, 'imspec')
    if spec_at is None:
        return False
    if kind == 'Scene' and none(graph, spec_at):
        return True
    if safe_image(graph, statement, kind):
        return True
    spec = graph.nodes[spec_at]
    if spec.kind != 'tuple' or len(spec.children) != 7:
        return False
    name, image, tag, transforms, layer, zorder, behind = (graph.nodes[index] for index in spec.children)
    if (name.kind != 'tuple' or not name.children or image.kind != 'none' or tag.kind != 'none'
            or transforms.kind != 'list' or behind.kind != 'list' or behind.children
            or layer.kind not in ('none', 'unicode', 'bytes') or zorder.kind != 'none'):
        return False
    for transform in transforms.children:
        resolved = expression(graph, transform)
        if not isinstance(resolved, ast.Name) or resolved.id not in TRANSFORMS:
            return False
    atl = field(graph, statement, 'atl')
    return atl is None or none(graph, atl) or safe_atl(graph, atl)


def transition(node):
    if isinstance(node, ast.Constant):
        return node.value is None
    if isinstance(node, ast.Name):
        return node.id in TRANSITIONS or node.id == 'dissolve'
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'Dissolve'
            and len(node.args) == 1 and number(node.args[0])
            and all(item.arg in ('alpha', 'time_warp') and number(item.value) for item in node.keywords))


def transition_node(graph, index):
    value = expression(graph, index)
    if value is not None or index is None:
        return transition(value)
    raw = _text_name(graph.nodes[index])
    if raw is None or len(raw) > 128:
        return False
    try:
        return transition(ast.parse(raw, mode='eval').body)
    except (SyntaxError, ValueError):
        return False


def benign_python(graph, statement):
    index = field(graph, statement, 'code')
    if symbol(graph, index) != ('renpy.ast', 'PyCode'):
        return False
    state = graph.nodes[graph.nodes[index].state]
    leaf = scalar(graph, state.children[1])
    if leaf is None:
        return False
    source = _text_name(graph.nodes[leaf])
    if source is None or len(source) > 4096:
        return False
    try:
        node = ast.parse(source, mode='eval').body
    except (SyntaxError, ValueError):
        return False
    if not isinstance(node, ast.Call):
        return False
    function = ast.unparse(node.func)
    if function == 'renpy.transition':
        return len(node.args) == 1 and not node.keywords and transition(node.args[0])
    return (function in ('renpy.pause', 'renpy.music.set_volume', 'renpy.music.play')
            and all(number(arg) for arg in node.args) and all(number(arg.value) for arg in node.keywords))


def transparent(graph, statement):
    role = symbol(graph, statement)
    if not role or role[0] != 'renpy.ast':
        return False
    kind = role[1]
    if kind == 'Pass':
        return True
    if kind == 'With':
        if safe_transition(graph, statement):
            return True
        paired = field(graph, statement, 'paired')
        return transition_node(graph, field(graph, statement, 'expr')) and (
            none(graph, paired) or transition_node(graph, paired))
    if kind in ('Show', 'Hide', 'Scene'):
        return visual(graph, statement, kind)
    if kind == 'Python':
        return benign_python(graph, statement)
    if kind == 'UserStatement':
        source = _text_name(graph.nodes[field(graph, statement, 'line')]) or ''
        static_audio = r'stop music(?: fadeout [0-9]+(?:\.[0-9]+)?)?|play music "[^"\r\n]+"(?: fade(?:in|out) [0-9]+(?:\.[0-9]+)?)*'
        return re.fullmatch(static_audio, source) is not None
    return False


def prove_named_transforms(graph):
    qualified = {}
    for index in range(len(graph.nodes)):
        if symbol(graph, index) != ('renpy.ast', 'Transform'):
            continue
        record = attrs(graph, index)
        name = _text_name(graph.nodes[record['varname'][0]])
        if name in TRANSFORMS:
            qualified[name] = safe_atl(graph, record['atl'][0])
    return qualified
