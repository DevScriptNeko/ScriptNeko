# SPDX-License-Identifier: GPL-3.0-only
"""Qualified source speakers for straight-line Caffeine continuation statements."""

from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Cancellation, Document, FormatError

from .arcade_continuation import END, alias, field, owner, unpack_say
from .character_names import CharacterNamedRpyc
from .compiled import _frame
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import symbol

from .caffeine_continuation_flow import transparent


VARIANT = 'rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2'
IDENTITY = 'vn_renpy_container:caffeine-source-continuations'
UNNAMED = frozenset({'ta', 'nlv', 'centre', 'centered'})


def lineage(frame, graph, names, cancellation, *, through_visuals=False):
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
            if through_visuals and transparent(graph, previous):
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


class CaffeineContinuations:
    api_version = 1
    version = '1.0.0'
    format_id = IDENTITY

    def __init__(self, cancellation=None):
        self.parent = CharacterNamedRpyc()
        self.cancellation = cancellation or Cancellation()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or config.get('variant') != VARIANT or set(config) != {'variant', 'names', 'definitions'}:
            raise FormatError('config', 'Expected the pinned native Caffeine character projection')
        self.parent.validate_config(config)

    def qualify(self, raw, config):
        self.validate_config(config)
        original = self.parent.parse(raw, config)
        frame = _frame(raw, VARIANT)
        graph = parse_graph(frame.payload, self.cancellation, symbolic_items=True)
        relations = lineage(frame, graph, config['names'], self.cancellation, through_visuals=True)
        by_key = {unit.key: unit for unit in original.units}
        qualified = {}
        for key, from_key in relations.items():
            target, source = by_key.get(key), by_key.get(from_key)
            if (target is not None and target.speaker == 'extend' and source is not None
                    and source.speaker not in (None, 'extend') and source.order < target.order):
                qualified[key] = source.speaker
        units = tuple(replace(unit, speaker=qualified[unit.key]) if unit.key in qualified else unit
                      for unit in original.units)
        return Document(self.format_id, raw, units, None, original.diagnostics), original

    def parse(self, raw, config):
        return self.qualify(raw, config)[0]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id or document.state is not None:
            raise FormatError('snapshot', 'Expected the source Caffeine continuation document')
        before, parent = self.qualify(document.raw, config)
        if before != document:
            raise FormatError('snapshot', 'Caffeine continuation projection changed from its source')
        edits = targets(translations, {unit.key for unit in before.units})
        output = self.parent.render(parent, edits, config)
        fresh = self.parse(output, config)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in before.units)
        if fresh.units != expected:
            raise FormatError('speaker', 'Native render changed Caffeine continuation attribution')
        return output
