# SPDX-License-Identifier: GPL-3.0-only
"""Project only the three continuations with an audited native camera boundary."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError

from .arcade_continuation import END, alias, field, owner, unpack_say
from .caffeine_continuation_flow import transparent
from .caffeine_route_continuations import CaffeineRouteContinuations, VARIANT
from .compiled import _frame, _text_name
from .compiled_graph import parse_graph
from .compiled_ui import scalar, symbol


# Say wrapper, camera call, target text leaf, earlier Say wrapper and earlier text leaf.
SITES = {
    'tch_2_4.rpyc': (11753, 11733, 11770, 11691, 11707,
                    '7f5db85d5ee0622daa39a7c8ecc49966089d03bf5f0b9ecfb7b18f790171037e'),
    'oceane_epilogue.rpyc': (9447, 9389, 9463, 9296, 9312,
                           '285f3e02cb6723fda8d7761a55030bb898bf126823548cfaee8c277730353530'),
    'oceane_newspaper.rpyc': (11474, 11455, 11490, 11412, 11429,
                            '5804ee5e0f92ffea1c95c0eca0f3eb83844f0d9b7090b3eadb8dfccaa44b4aa9'),
}


def camera_code_pin(graph, node):
    if symbol(graph, node) != ('renpy.ast', 'Python'):
        return None
    code = field(graph, node, 'code')
    if code is None or symbol(graph, code) != ('renpy.ast', 'PyCode'):
        return None
    state_id = graph.nodes[code].state
    if state_id is None or len(graph.nodes[state_id].children) < 2:
        return None
    state = graph.nodes[state_id]
    value = scalar(graph, state.children[1])
    source = _text_name(graph.nodes[value]) if value is not None else None
    return sha256(source.encode()).hexdigest() if source is not None else None


def checked_pair(frame, graph, member):
    target, camera, target_leaf, previous, previous_leaf, code_pin = SITES[member]
    issue = FormatError('speaker', 'The pinned Caffeine camera continuation no longer matches its source')
    if max(target, camera, previous) >= len(graph.nodes):
        raise issue
    target_location, previous_location = owner(graph, target), owner(graph, previous)
    if target_location is None or previous_location is None or target_location[0] != previous_location[0]:
        raise issue
    block, stop = target_location
    start = previous_location[1]
    middle = graph.nodes[block].children[start + 1:stop]
    if not middle or symbol(graph, middle[0]) != END or middle.count(camera) != 1:
        raise issue
    if any(not transparent(graph, node) for node in middle[1:] if node != camera):
        raise issue
    if any(owner(graph, node) != (block, start + offset) for offset, node in enumerate(middle, start=1)):
        raise issue
    if camera_code_pin(graph, camera) != code_pin:
        raise issue
    end_say, anchor = unpack_say(graph, target), unpack_say(graph, previous)
    if end_say is None or anchor is None or alias(graph, end_say) != 'extend' or alias(graph, anchor) in (None, 'extend'):
        raise issue
    if field(graph, end_say, 'what') != target_leaf or field(graph, anchor, 'what') != previous_leaf:
        raise issue
    name = field(graph, target, 'filename')
    name = _text_name(graph.nodes[name]) if name is not None else None
    if not name or name.replace('\\', '/').rsplit('/', 1)[-1] != member.removesuffix('c'):
        raise issue
    return (f'rpyc-slot-{frame.slot:02d}-literal-{target_leaf:06d}',
            f'rpyc-slot-{frame.slot:02d}-literal-{previous_leaf:06d}')


class CaffeineCameraContinuations(CaffeineRouteContinuations):
    format_id = 'vn_renpy_container:caffeine-camera-continuations'

    def options(self, config):
        member = config.get('member') if isinstance(config, Mapping) else None
        if type(member) is not str or member not in SITES:
            raise FormatError('config', 'Select a qualified Caffeine camera continuation')
        options = {key: value for key, value in config.items() if key != 'member'}
        self.base.validate_config(options)
        return member, options

    def qualify(self, raw, config):
        member, options = self.options(config)
        projected, original = self.base.qualify(raw, options)
        frame = _frame(raw, VARIANT)
        graph = parse_graph(frame.payload, self.cancellation, symbolic_items=True)
        target_key, previous_key = checked_pair(frame, graph, member)
        units = {unit.key: unit for unit in projected.units}
        target, previous = units.get(target_key), units.get(previous_key)
        if target is None or previous is None or target.speaker != 'extend' or previous.speaker in (None, 'extend'):
            raise FormatError('speaker', 'The pinned Caffeine continuation lost its authored predecessor')
        if previous.order >= target.order:
            raise FormatError('speaker', 'The Caffeine predecessor order changed')
        updated = tuple(replace(unit, speaker=previous.speaker) if unit is target else unit for unit in projected.units)
        return Document(self.format_id, raw, updated, None, projected.diagnostics), original
