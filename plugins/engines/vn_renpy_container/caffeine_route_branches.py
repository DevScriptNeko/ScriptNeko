# SPDX-License-Identifier: GPL-3.0-only
import ast

from scriptneko.sdk import FormatError

from . import caffeine_continuation_flow as flow, caffeine_route_atl as expanded
from .arcade_continuation import END, alias, field, owner, unpack_say
from .arcade_flow import expression
from .caffeine_continuations import UNNAMED
from .compiled import _text_name
from .compiled_ui import symbol


BRANCH_SITES = {'tch_caffeine.rpyc': (5081, 4951, 'tak', 'rpyc-slot-02-literal-005097'), 'kaldi_2.rpyc': (4488, 4351, 'kal', 'rpyc-slot-02-literal-004504'), 'kaldi_1.rpyc': (9374, 9270, 'ta', 'rpyc-slot-02-literal-009390')}
VERIFIED_ATL_SITES = {'true_ending_revelation.rpyc': (18919, 'rpyc-slot-02-literal-018935'), 'clockwork.rpyc': (20947, 'rpyc-slot-02-literal-020963'), 'true_ending_confrontation.rpyc': (17459, 'rpyc-slot-02-literal-017475'), 'prologue_2.rpyc': (24174, 'rpyc-slot-02-literal-024190')}


def text(graph, node, key):
    index = field(graph, node, key)
    return _text_name(graph.nodes[index]) if index is not None else None

def statements(graph, container, key):
    index = field(graph, container, key)
    assert graph.nodes[index].kind == 'list'
    return graph.nodes[index].children

def require_role(graph, node, role):
    assert symbol(graph, node) == ('renpy.ast', role)

def layout(graph, node):
    block, offset = owner(graph, node)
    return graph.nodes[block].children, offset

def say_key(frame, graph, wrapper, speaker_expected):
    say = unpack_say(graph, wrapper)
    assert say is not None and alias(graph, say) == speaker_expected
    return f'rpyc-slot-{frame.slot:02d}-literal-{field(graph, say, "what"):06d}'

def verify_predecessor(graph, node, previous, label):
    linear, position = layout(graph, node)
    assert linear[position - 1] == previous and text(graph, previous, 'name') == label
    require_role(graph, previous, 'Label')
    assert graph.nodes[field(graph, previous, 'parameters')].kind == 'none'
    return statements(graph, previous, 'block')

def parse_condition(graph, index):
    value = expression(graph, index)
    if value is not None:
        return value
    source = _text_name(graph.nodes[index])
    assert source is not None
    return ast.parse(source, mode='eval').body

def branches(graph, node, expected):
    require_role(graph, node, 'If')
    found = []
    for entry, condition in zip(statements(graph, node, 'entries'), expected, strict=True):
        expr, body = graph.nodes[entry].children
        assert ast.dump(parse_condition(graph, expr)) == ast.dump(ast.parse(condition, mode='eval').body)
        found.append(graph.nodes[body].children)
    return found

def static_jump(graph, node, target):
    require_role(graph, node, 'Jump')
    assert text(graph, node, 'target') == target and graph.nodes[field(graph, node, 'expression')].value is False

def resolve(frame, graph, member, existing_links):
    target, predecessor, actor, wanted_key = BRANCH_SITES[member]
    anchor = say_key(frame, graph, predecessor, actor)
    assert say_key(frame, graph, target, 'extend') == wanted_key
    if member == 'tch_caffeine.rpyc':
        require_role(graph, 5071, 'Label')
        assert text(graph, 5071, 'name') == 'cuppingroom_oceane_fire'
        assert graph.nodes[field(graph, 5071, 'parameters')].kind == 'none'
        linear, offset = layout(graph, 5071)
        assert linear[offset - 1] == 4994
        body = verify_predecessor(graph, 4994, 4079, 'tch_caffeine_elizaonly')
        assert tuple(body[-2:]) == (predecessor, 4983)
        require_role(graph, 4983, 'EndTranslate')
        choices = ('fire', 'changeofstate', 'protection')
        for child, name in zip(branches(graph, 4994, [f'oceane_lore_{part}_caffeine == True' for part in choices]),
                               choices, strict=True):
            jump, = child
            static_jump(graph, jump, f'cuppingroom_oceane_{name}')
        assert statements(graph, 5071, 'block')[0] == target
        entries = ['Jump 5013 from If 4994', 'fallthrough when no condition of If 4994 selects another label']
    elif member == 'kaldi_2.rpyc':
        body = verify_predecessor(graph, 4395, 8, 'kaldi_2')
        assert tuple(body[-2:]) == (predecessor, 4383)
        require_role(graph, 4383, 'EndTranslate')
        other, fallback = branches(graph, 4395, ('moriya_3 == True or cuppingroom_3 == True', 'True'))
        jump, = other
        static_jump(graph, jump, 'kaldi_2_oceane')
        assert tuple(fallback[:4]) == (4434, 4453, 4477, target)
        assert all(flow.transparent(graph, node) for node in fallback[:3])
        entries = ['completed label kaldi_2 enters If 4395; false route only, through With/Show/With']
    else:
        body = verify_predecessor(graph, 9355, 8279, 'kaldi_joke')
        assert tuple(body[-4:]) == (predecessor, 9302, 9312, 9344)
        for node in (9302, 9344):
            require_role(graph, node, 'EndTranslate')
        assert existing_links[say_key(frame, graph, 9312, 'extend')] == anchor
        yes, no = branches(graph, 9355, ('sparkwood_3', 'True'))
        assert tuple(yes) == (target, 9406, 9416) and tuple(no) == (9430,)
        require_role(graph, 9406, 'EndTranslate')
        static_jump(graph, 9416, 'kaldi_joke_2')
        static_jump(graph, 9430, 'kaldi_joke_2')
        entries = ['completed label kaldi_joke enters If 9355; true route only; existing extend retains the last Say']
    return dict(target_key=wanted_key, predecessor_key=anchor, source_speaker_alias=actor,
                named_character=actor != 'ta', exact_incoming_edges=entries)


def verified_atl_lineage(frame, graph, names, cancellation, *, through_visuals=False):
    qualified = set(names) | UNNAMED
    found = {}
    for wrapper in range(len(graph.nodes)):
        cancellation.check()
        say = unpack_say(graph, wrapper)
        if say is None or alias(graph, say) != 'extend':
            continue
        place = owner(graph, wrapper)
        if place is None:
            continue
        group, at = place
        rows = graph.nodes[group].children
        while at:
            cancellation.check()
            previous = rows[at - 1]
            if owner(graph, previous) != (group, at - 1):
                break
            if through_visuals and expanded.transparent(graph, previous):
                at -= 1
                continue
            if at < 2 or symbol(graph, previous) != END:
                break
            prior = rows[at - 2]
            preceding = unpack_say(graph, prior)
            if preceding is None or owner(graph, prior) != (group, at - 2):
                break
            speaker = alias(graph, preceding)
            if speaker in qualified:
                current, anchor = (field(graph, row, 'what') for row in (say, preceding))
                if current is not None and anchor is not None:
                    source = f'rpyc-slot-{frame.slot:02d}-literal-{current:06d}'
                    destination = f'rpyc-slot-{frame.slot:02d}-literal-{anchor:06d}'
                    if found.setdefault(source, destination) != destination:
                        raise FormatError('speaker', 'Caffeine continuation has conflicting authored predecessors')
                break
            if speaker != 'extend':
                break
            at -= 2
    return found
