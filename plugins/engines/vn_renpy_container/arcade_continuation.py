# SPDX-License-Identifier: GPL-3.0-only
"""Project Arcade Spirits continuation speakers from consecutive base translations."""
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Cancellation, Document, FormatError

from .arcade_story_ui import ArcadeNamedStoryUI
from .character_names import CharacterNamedRpyc
from .compiled import _frame, _text_name
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import attrs, symbol


FORMAT = 'vn_renpy_container:arcade-continuation-speaker'
VARIANT = 'rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4'
SAY = ('renpy.ast', 'Say')
TRANSLATE = ('renpy.ast', 'Translate')
END = ('renpy.ast', 'EndTranslate')
# Exact installed source declarations are all Character calls, with no record_say
# or kind override. Runtime display names remain whatever the base codec returns.
SPEAKERS = frozenset({
    'angryparent', 'ashley', 'clyde', 'deco', 'francine', 'gavin', 'gaviniris', 'girlrando_tickets',
    'hamza', 'iris', 'juniper', 'juniperiris', 'michelle', 'naomi', 'narrator', 'percy', 'player',
    'queenbee', 'rando', 'reviewer', 'rivalgang', 'sue', 'teo',
})


def field(graph, record, key):
    item = attrs(graph, record).get(key)
    return item[0] if item is not None else None


def unpack_say(graph, wrapper):
    if symbol(graph, wrapper) != TRANSLATE:
        return None
    language, block = (field(graph, wrapper, name) for name in ('language', 'block'))
    if (language is None or graph.nodes[language].kind != 'none' or block is None
            or graph.nodes[block].kind != 'list' or len(graph.nodes[block].children) != 1):
        return None
    statement, = graph.nodes[block].children
    if symbol(graph, statement) != SAY or graph.incoming[statement] != [(block, 0)]:
        return None
    return statement


def alias(graph, statement):
    speaker = field(graph, statement, 'who')
    return _text_name(graph.nodes[speaker]) if speaker is not None else None


def owner(graph, record):
    candidates = [(node, offset) for node, offset in graph.incoming[record]
                  if graph.nodes[node].kind == 'list' and offset >= 0]
    return candidates[0] if len(candidates) == 1 else None


def links(raw, cancel):
    frame = _frame(raw, VARIANT)
    graph = parse_graph(frame.payload, cancel, symbolic_items=True)
    after = {}
    for wrapper in range(len(graph.nodes)):
        cancel.check()
        current = unpack_say(graph, wrapper)
        if current is None or alias(graph, current) != 'extend' or (site := owner(graph, wrapper)) is None:
            continue
        group, offset = site
        statements = graph.nodes[group].children
        while offset >= 2 and symbol(graph, statements[offset - 1]) == END:
            cancel.check()
            prior_wrapper = statements[offset - 2]
            prior = unpack_say(graph, prior_wrapper)
            if prior is None or owner(graph, prior_wrapper) != (group, offset - 2):
                break
            speaker = alias(graph, prior)
            if speaker in SPEAKERS:
                source, destination = (field(graph, index, 'what') for index in (current, prior))
                if source is None or destination is None:
                    break
                key = f'rpyc-slot-{frame.slot:02d}-literal-{source:06d}'
                candidate = f'rpyc-slot-{frame.slot:02d}-literal-{destination:06d}'
                previous = after.setdefault(key, candidate)
                if previous != candidate:
                    raise FormatError('speaker', 'Ambiguous Arcade Spirits continuation source')
                break
            if speaker != 'extend':
                break
            offset -= 2
    return after


class ArcadeContinuationSpeakers:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()

    def select(self, config):
        if not isinstance(config, Mapping) or set(config) != {'base', 'variant', 'names', 'definitions'}:
            raise FormatError('config', 'Expected exact Arcade Spirits continuation configuration')
        baseline = config['base']
        if config['variant'] != VARIANT or baseline not in ('story', 'story-ui'):
            raise FormatError('config', 'Expected qualified Arcade Spirits continuation dialect')
        adapter = ArcadeNamedStoryUI() if baseline == 'story-ui' else CharacterNamedRpyc()
        options = {key: config[key] for key in ('variant', 'names', 'definitions')}
        adapter.validate_config(options)
        return adapter, options

    def validate_config(self, config):
        self.select(config)

    def projection(self, original):
        by_key = {unit.key: unit for unit in original.units}
        projection = []
        mapping = links(original.raw, self.cancellation)
        for unit in original.units:
            self.cancellation.check()
            preceding = by_key.get(mapping.get(unit.key))
            if unit.speaker == 'extend' and preceding is not None and preceding.speaker not in (None, 'extend'):
                unit = replace(unit, speaker=preceding.speaker)
            projection.append(unit)
        return Document(FORMAT, original.raw, tuple(projection), None, original.diagnostics)

    def parse(self, raw, config):
        adapter, options = self.select(config)
        return self.projection(adapter.parse(raw, options))

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != FORMAT:
            raise FormatError('snapshot', 'Expected the original Arcade continuation document')
        adapter, options = self.select(config)
        original = adapter.parse(document.raw, options)
        projection = self.projection(original)
        if projection != document:
            raise FormatError('snapshot', 'Arcade continuation projection differs from its source')
        edits = targets(translations, {unit.key for unit in projection.units})
        if projection != document:
            raise FormatError('snapshot', 'Arcade continuation projection changed during target capture')
        output = adapter.render(original, edits, options)
        fresh = self.projection(adapter.parse(output, options))
        if fresh.units != tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in projection.units):
            raise FormatError('speaker', 'Native export changed Arcade continuation speaker metadata')
        return output

