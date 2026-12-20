# SPDX-License-Identifier: GPL-3.0-only
"""Recipe-scoped adapter for the seven independently proven Caffeine links."""

from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Cancellation, Document, FormatError

from .arcade_continuation import alias, field, unpack_say
from .caffeine_continuations import CaffeineContinuations, VARIANT, lineage
from .caffeine_route_branches import BRANCH_SITES, VERIFIED_ATL_SITES, resolve, verified_atl_lineage
from .compiled import _frame, _text_name
from .compiled_editable import targets
from .compiled_graph import parse_graph


class CaffeineRouteContinuations:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_renpy_container:caffeine-verified-route-continuations'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()
        self.base = CaffeineContinuations(self.cancellation)

    def options(self, config):
        if not isinstance(config, Mapping):
            raise FormatError('config', 'Expected the exact Caffeine member projection')
        member = config.get('member')
        if member not in BRANCH_SITES and member not in VERIFIED_ATL_SITES:
            raise FormatError('config', 'The Caffeine member has no qualified route continuation')
        original = {key: value for key, value in config.items() if key != 'member'}
        self.base.validate_config(original)
        return member, original

    def validate_config(self, config):
        self.options(config)

    def qualify(self, raw, config):
        member, options = self.options(config)
        previous, original = self.base.qualify(raw, options)
        frame = _frame(raw, VARIANT)
        graph = parse_graph(frame.payload, self.cancellation, symbolic_items=True)
        if member in BRANCH_SITES:
            record, _, _, key = BRANCH_SITES[member]
            links = lineage(frame, graph, options['names'], self.cancellation, through_visuals=True)
            relation = resolve(frame, graph, member, links)
            anchor = relation['predecessor_key']
        else:
            record, key = VERIFIED_ATL_SITES[member]
            links = verified_atl_lineage(frame, graph, options['names'], self.cancellation, through_visuals=True)
            anchor = links.get(key)
        say = unpack_say(graph, record)
        filename = field(graph, record, 'filename')
        source_name = _text_name(graph.nodes[filename]) if filename is not None else None
        expected_name = member.removesuffix('c')
        if (say is None or alias(graph, say) != 'extend' or source_name is None
                or source_name.replace('\\', '/').rsplit('/', 1)[-1] != expected_name):
            raise FormatError('speaker', 'The native Caffeine continuation differs from its member')
        by_key = {unit.key: unit for unit in previous.units}
        speaker, target = by_key.get(anchor), by_key.get(key)
        if (speaker is None or target is None or speaker.speaker in (None, 'extend')
                or target.speaker != 'extend' or speaker.order >= target.order):
            raise FormatError('speaker', 'The qualified Caffeine route lost its source predecessor')
        units = tuple(replace(unit, speaker=speaker.speaker) if unit.key == key else unit for unit in previous.units)
        return Document(self.format_id, raw, units, None, previous.diagnostics), original

    def parse(self, raw, config):
        return self.qualify(raw, config)[0]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id or document.state is not None:
            raise FormatError('snapshot', 'Expected the exact Caffeine route document')
        before, original = self.qualify(document.raw, config)
        if before != document:
            raise FormatError('snapshot', 'Caffeine route projection changed from its source')
        edit = targets(translations, {row.key for row in before.units})
        _, options = self.options(config)
        output = self.base.parent.render(original, edit, options)
        fresh = self.parse(output, config)
        expected = tuple(replace(row, source=edit.get(row.key, row.source)) for row in before.units)
        if fresh.units != expected:
            raise FormatError('speaker', 'Native rewrite changed Caffeine route attribution')
        return output
