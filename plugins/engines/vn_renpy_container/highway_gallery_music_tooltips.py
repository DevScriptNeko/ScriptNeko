# SPDX-License-Identifier: GPL-3.0-only
"""Expose five exact Highway gallery and music-room tooltips."""
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document, FormatError

from .compiled_graph import MAX_LITERAL, parse_graph
from .compiled_ui import Span, our_life_scalar, string_positions, ui_controls
from .highway_preferences import _display_kind
from .highway_ui import CID as AUTHORED_CID, DIALECT, HighwayAuthoredUI, HighwayDisplay

CID = 'vn_renpy_container:highway-blossoms-gallery-music-tooltips'
FIELDS = {
    'extras.rpy': ((245, 246, 247, 275), ('renpy.ui', '_imagebutton')),
    'musicroom.rpy': ((44,), ('renpy.sl2.sldisplayables', 'sl2bar')),
}


class ExactTooltipDisplay(HighwayDisplay):
    def __init__(self, filename):
        super().__init__()
        self.filename = filename

    def spans(self, raw, variant, **options):
        frame, old, strings, menus = super().spans(raw, variant, **options)
        graph = parse_graph(frame.payload, self.cancellation, symbolic_items=True)
        lines, display_kind = FIELDS[self.filename]
        result = {}
        for idx, expression in enumerate(graph.nodes):
            leaf = our_life_scalar(graph, idx)
            if leaf is None:
                continue
            args_id = expression.children[1]
            args = graph.nodes[args_id]
            _, file, line, language = (graph.nodes[i].value for i in args.children)
            if file != 'game/' + self.filename or line not in lines or language != 3:
                continue
            if _display_kind(graph, idx, False) != display_kind:
                continue
            if graph.incoming[leaf] != [(args_id, 0)] or graph.incoming[args_id] != [(idx, 1)]:
                continue
            node = graph.nodes[leaf]
            if len(node.value) > MAX_LITERAL or not node.value.startswith('__'):
                continue
            located = string_positions(node.value, 'display')
            if len(located) != 1 or line in result:
                raise FormatError('variant', 'Ambiguous native gallery or music-room tooltip')
            begin, end, source = located[0]
            if ui_controls(source, 'display') != ((), True):
                raise FormatError('control', 'Invalid native gallery or music-room tooltip controls')
            result[line] = Span(f'ui-tooltip-{line:04d}', leaf, node.start, node.stop,
                                begin, end, source, node.value, (), 'display')
        if result.keys() != set(lines):
            raise FormatError('variant', 'Required gallery or music-room tooltips are absent')
        return frame, old + tuple(result[line] for line in lines), strings, menus


class HighwayGalleryMusicTooltips:
    api_version = 1
    format_id = CID
    version = '1.0.0'

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'tooltip_file'}
                or config['variant'] != DIALECT or type(config['tooltip_file']) is not str
                or config['tooltip_file'] not in FIELDS):
            raise FormatError('config', 'Expected an exact gallery or music-room settings source')

    def authored(self, config):
        self.validate_config(config)
        codec = HighwayAuthoredUI()
        codec.ui = ExactTooltipDisplay(config['tooltip_file'])
        return codec

    def parse(self, raw, config):
        parent = self.authored(config)
        return replace(parent.parse(raw, {'variant': DIALECT}), format_id=CID)

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != CID:
            raise FormatError('snapshot', 'Expected the original gallery or music-room tooltip document')
        parent = self.authored(config)
        return parent.render(replace(document, format_id=AUTHORED_CID), translations, {'variant': DIALECT})

