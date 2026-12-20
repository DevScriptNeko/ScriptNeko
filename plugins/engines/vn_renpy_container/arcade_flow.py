# SPDX-License-Identifier: GPL-3.0-only
"""Source-pinned Arcade Spirits continuation speakers around non-say actions."""
import ast
from dataclasses import replace
import re

from scriptneko.sdk import Document, FormatError

from .arcade_continuation import (
    ArcadeContinuationSpeakers, END, SPEAKERS, VARIANT, alias, field, owner, unpack_say,
)
from .compiled import _frame, _text_name
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import scalar, symbol

FORMAT = 'vn_renpy_container:arcade-continuation-flow'
AUDIO_LABELS = frozenset({'duckvoice','ducksound'})


def expression(graph, index):
    if index is None:
        return None
    leaf = scalar(graph, index)
    if leaf is None:
        return None
    source = _text_name(graph.nodes[leaf])
    if source is None or len(source) > 4096:
        return None
    try:
        return ast.parse(source, mode='eval').body
    except (SyntaxError, RecursionError):
        return None


def literal(node):
    return isinstance(node, ast.Constant) and type(node.value) in (str, int, float, bool, type(None))


def none(graph, index):
    return index is not None and graph.nodes[index].kind == 'none'


def safe_call(graph, statement):
    target = _text_name(graph.nodes[field(graph, statement,'label')])
    indirect = graph.nodes[field(graph, statement,'expression')]
    if target not in AUDIO_LABELS or indirect.kind != 'bool' or indirect.value is not False:
        return False
    args = field(graph, statement,'arguments')
    if symbol(graph,args) != ('renpy.ast','ArgumentInfo'):
        return False
    if not all(none(graph,field(graph,args,key)) for key in ('extrakw','extrapos')):
        return False
    values = graph.nodes[field(graph,args,'arguments')].children
    if not values or len(values) > 2:
        return False
    for pair in values:
        name, expr = graph.nodes[pair].children
        if not (none(graph,name) or _text_name(graph.nodes[name]) in ('delayed', 'quip')) or not literal(expression(graph,expr)):
            return False
    return True


def safe_transition(graph, statement):
    if not none(graph,field(graph,statement,'paired')):
        return False
    node = field(graph,statement,'expr')
    if none(graph,node):
        return True
    node = expression(graph,node)
    if isinstance(node,ast.Name):
        return node.id == 'dissolve'
    return isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id == 'Dissolve' \
        and len(node.args) == 1 and literal(node.args[0]) and not node.keywords


def safe_image(graph, statement, kind):
    spec = graph.nodes[field(graph,statement,'imspec')]
    if kind == 'Show' and not none(graph,field(graph,statement,'atl')):
        return False
    if spec.kind != 'tuple' or len(spec.children) != 7:
        return False
    name, image, tag, transforms, layer, zorder, behind = (graph.nodes[x] for x in spec.children)
    if (name.kind != 'tuple' or not name.children or image.kind != 'none'
            or tag.kind not in ('none','bytes','unicode') or transforms.kind != 'list' or transforms.children
            or layer.kind not in ('none','bytes','unicode') or behind.kind != 'list' or behind.children):
        return False
    return zorder.kind == 'none' or literal(expression(graph,spec.children[5]))


def safe_audio_statement(graph, statement):
    line = _text_name(graph.nodes[field(graph,statement,'line')])
    match = re.fullmatch(r'play (?:music|sound|ambient) (.+)', line or '')
    if not match:
        return False
    source = match[1]
    try:
        return literal(ast.parse(source, mode='eval').body)
    except (SyntaxError,RecursionError):
        return False


def transparent(graph, statement):
    role = symbol(graph,statement)
    if not role or role[0] != 'renpy.ast':
        return False
    kind = role[1]
    if kind == 'Pass':
        return True
    if kind == 'Call':
        return safe_call(graph,statement)
    if kind == 'With':
        return safe_transition(graph,statement)
    if kind in ('Show','Hide'):
        return safe_image(graph,statement,kind)
    return kind == 'UserStatement' and safe_audio_statement(graph,statement)


def flow_links(raw, cancellation):
    frame = _frame(raw, VARIANT)
    graph = parse_graph(frame.payload,cancellation,symbolic_items=True)
    added = {}
    for wrapper in range(len(graph.nodes)):
        cancellation.check()
        current = unpack_say(graph,wrapper)
        if current is None or alias(graph,current) != 'extend' or (site := owner(graph,wrapper)) is None:
            continue
        source = field(graph,current,'what')
        key = f'rpyc-slot-{frame.slot:02d}-literal-{source:06d}'
        group, offset = site
        statements = graph.nodes[group].children
        crossed = False
        while offset > 0:
            cancellation.check()
            previous = statements[offset-1]
            if owner(graph,previous) != (group,offset-1):
                break
            if transparent(graph,previous):
                crossed = True
                offset -= 1
                continue
            if offset < 2 or symbol(graph,previous) != END or (prior := unpack_say(graph,statements[offset-2])) is None:
                break
            if owner(graph,statements[offset-2]) != (group,offset-2):
                break
            name = alias(graph,prior)
            if name in SPEAKERS:
                destination = field(graph,prior,'what')
                if crossed and destination is not None:
                    added[key] = f'rpyc-slot-{frame.slot:02d}-literal-{destination:06d}'
                break
            if name != 'extend':
                break
            offset -= 2
    return added


class ArcadeContinuationFlow(ArcadeContinuationSpeakers):
    format_id = FORMAT

    def projection(self, original):
        baseline = super().projection(original)
        previous = {unit.key:unit for unit in baseline.units}
        links = flow_links(original.raw,self.cancellation)
        units = []
        for unit in baseline.units:
            match = previous.get(links.get(unit.key))
            if unit.speaker == 'extend' and match is not None and match.speaker not in ('extend',None):
                unit = replace(unit,speaker=match.speaker)
            units.append(unit)
        return Document(FORMAT,original.raw,tuple(units),None,original.diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError('snapshot','Expected original Arcade flow document')
        adapter, options = self.select(config)
        original = adapter.parse(document.raw,options)
        before = self.projection(original)
        if before != document:
            raise FormatError('snapshot','Original Arcade flow has changed')
        edits = targets(translations,{unit.key for unit in before.units})
        if before != document:
            raise FormatError('snapshot','Original Arcade flow changed during target capture')
        output = adapter.render(original,edits,options)
        fresh = self.projection(adapter.parse(output,options))
        if fresh.units != tuple(replace(unit,source=edits.get(unit.key,unit.source)) for unit in before.units):
            raise FormatError('speaker','Native export changed Arcade flow attribution')
        return output
