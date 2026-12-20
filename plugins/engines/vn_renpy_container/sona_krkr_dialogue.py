"""Bounded Sona-Nyl custom statement text. No RPYC object execution.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
import struct
import unicodedata
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import MAX_BYTES, MAX_UNITS, _RPC2, _attributes, _frame, _metadata, _same
from .compiled_editable import configuration as capture_config
from .compiled_graph import MAX_PICKLE, parse_graph

FORMAT = 'vn_renpy_container:sona-krkr-dialogue'
VARIANT = 'sona-krkr-7.5.3.22090809-py2-plain-v1'
CARET_VARIANT = 'sona-krkr-7.5.3.22090809-py2-caret-v2'
ANGLE_VARIANT = 'sona-krkr-7.5.3.22090809-py2-pacing-angle-v3'
DELAY_VARIANT = 'sona-krkr-7.5.3.22090809-py2-authored-delay-v4'
EXACT_PAUSE, EXACT_TAB = ('sona-krkr-7.5.3.22090809-py2-exact-pause-v5', 'sona-krkr-7.5.3.22090809-py2-exact-trailing-tab-v5')
FRAME = 'rpyc-7.5.3.22090809-py2-unlocked-literals-v1'
LITERAL = re.compile(r""""(?:[^"\\\x00-\x1f]|\\["'\\nrt])*"|'(?:[^'\\\x00-\x1f]|\\["'\\nrt])*'""")
ESCAPE = re.compile(r"""\\(["'\\nrt])""")
ESCAPED = {'n': '\n', 'r': '\r', 't': '\t', '\\': '\\', '"': '"', "'": "'"}
SPEAKER = re.compile(r'【([^【】\x00-\x1f]{1,60})】[ \t]*\Z')
UNSAFE = re.compile(r'[\x00-\x1f\x7f\[\]{}<>\\|【】]')


@dataclass(frozen=True)
class Span:
    expression: tuple[int, int]
    source_line: tuple[int, int]


def control_shape(value, allow_carets):
    if (type(value) is not str or not 0 < len(value) <= 65536 or not value.strip()
            or UNSAFE.search(value) is not None
            or any(unicodedata.category(c).startswith('C') for c in value)):
        return None
    count = value.count('^')
    if count == 0:
        return ()
    if not allow_carets or count > 256:
        return None
    # Preserve every literal token and whether it is adjacent to content.
    # No interpretation of the native display directive is needed.
    shape = tuple(bool(segment.strip()) for segment in value.split('^'))
    return shape if any(shape) else None



_ANGLE_UNSAFE = re.compile(r'[\x00-\x1f\x7f\[\]{}\\|【】]')
_PACING_TOKEN = re.compile(r'\^[A-Za-z][0-9]*|[<>^]')


def angle_shape(value):
    if (type(value) is not str or not 0 < len(value) <= 65536 or not value.strip()
            or _ANGLE_UNSAFE.search(value) is not None
            or any(unicodedata.category(c).startswith('C') for c in value)
            or value.count('<')>1 or ('<' in value and not value.rstrip().endswith('<'))):
        return None
    tokens=[]
    last=0
    for token in _PACING_TOKEN.finditer(value):
        segment=value[last:token.start()]
        tokens.append((token.group(),bool(segment.strip()),segment[:len(segment)-len(segment.lstrip())],
                       segment[len(segment.rstrip()):]))
        last=token.end()
    final=value[last:]
    if not final.strip() and not any(token[1] for token in tokens):
        return None
    return (tuple(tokens),bool(final.strip()),final[:len(final)-len(final.lstrip())],
            final[len(final.rstrip()):],value.rstrip().endswith('<'),value.rstrip().endswith('>'))


def selected_shape(value, variant):
    if type(value) is str and variant in {ANGLE_VARIANT, DELAY_VARIANT} and ('<' in value or '>' in value):
        return angle_shape(value)
    return control_shape(value, variant in {CARET_VARIANT, ANGLE_VARIANT, DELAY_VARIANT})



def children(node, kind, count):
    if node.kind == kind and len(node.children) == count:
        return node.children
    return ()


def exact_class(graph, node, name):
    return (node.kind == 'newobj' and not node.items_applied
            and len(node.children) == 2
            and graph.nodes[node.children[0]].value == ('renpy.ast', name))


def text_command(graph, parsed_id, attrs, dictionary, *, literal_tab=False):
    parsed = graph.nodes[parsed_id]
    expression_id = parsed.children[1]
    expression = graph.nodes[expression_id]
    if not exact_class(graph, expression, 'PyExpr'):
        return None
    args_id = expression.children[1]
    args = children(graph.nodes[args_id], 'tuple', 4)
    if (not args or tuple(graph.nodes[i].kind for i in args)
            != ('unicode', 'unicode', 'int', 'int')):
        return None
    value_id = args[0]
    line_id, line_edge = attrs['line']
    value, line = graph.nodes[value_id], graph.nodes[line_id]
    literal = value.value if value.kind == 'unicode' else ''
    if literal_tab:
        if not literal.startswith('"') or not literal.endswith('\t"') or literal.count('\t') != 1:
            return None
        literal = literal.replace('\t', r'\t')
    if (value.kind != 'unicode' or line.kind != 'unicode'
            or len(value.value) > 65538 or LITERAL.fullmatch(literal) is None
            or line.value != '_krkr text ' + value.value
            or graph.incoming[parsed_id] != [(dictionary, attrs['parsed'][1])]
            or graph.incoming[expression_id] != [(parsed_id, 1)]
            or graph.incoming[args_id] != [(expression_id, 1)]
            or graph.incoming[value_id] != [(args_id, 0)]
            or graph.incoming[line_id] != [(dictionary, line_edge)]):
        return None
    decoded = ESCAPE.sub(lambda match: ESCAPED[match[1]], value.value[1:-1])
    return decoded, Span((value.start, value.stop), (line.start, line.stop))


def statement(graph, node_id, dictionaries, *, literal_tab=False):
    node = graph.nodes[node_id]
    if not exact_class(graph, node, 'UserStatement'):
        return None
    result = _attributes(graph, node_id, dictionaries)
    if result is None:
        return None
    dictionary, attrs, exclusive = result
    if not exclusive or set(attrs) != {'code_block','rollback','name','translatable','filename',
            'translation_relevant','linenumber','line','next','parsed','block','subparses'}:
        return None
    parsed_id = attrs['parsed'][0]
    parsed = children(graph.nodes[parsed_id], 'tuple', 2)
    if not parsed:
        return None
    token = tuple(graph.nodes[i].value for i in children(graph.nodes[parsed[0]], 'tuple', 2))
    if (token == ('_krkr', 'newline') and graph.nodes[parsed[1]].kind == 'none'
            and graph.nodes[attrs['line'][0]].value == '_krkr newline'):
        return 'newline', None
    if token == ('_krkr', 'text'):
        decoded = text_command(graph, parsed_id, attrs, dictionary, literal_tab=literal_tab)
        if decoded is not None:
            return 'text', decoded
    return None


DELAY_LINE = re.compile(r'_krkr tag delay speed:"(nowait|user|x[0-9]{1,4}|[1-9][0-9]{0,3})"\Z')


def delay_speed(graph, node_id, dictionaries):
    nodes = graph.nodes
    node = nodes[node_id]
    if not exact_class(graph, node, "UserStatement"):
        return None
    result = _attributes(graph, node_id, dictionaries)
    if not result:
        return None
    dictionary, attrs, exclusive = result
    if not exclusive or "line" not in attrs or "parsed" not in attrs:
        return None
    line = nodes[attrs["line"][0]]
    found = DELAY_LINE.fullmatch(line.value) if line.kind == "unicode" else None
    if not found:
        return None
    parsed = nodes[attrs["parsed"][0]]
    pair = children(parsed, "tuple", 2)
    if not pair or graph.incoming[attrs["parsed"][0]] != [(dictionary, attrs["parsed"][1])]:
        return None
    command, operand = pair
    if tuple(nodes[i].value for i in children(nodes[command], "tuple", 2)) != ("_krkr", "tag"):
        return None
    data = children(nodes[operand], "tuple", 2)
    if not data or nodes[data[0]].kind != "unicode" or nodes[data[0]].value != "delay":
        return None
    arguments = nodes[data[1]]
    object_constructor = children(arguments, "newobj", 2)
    if (not object_constructor or not arguments.items_applied or len(arguments.items) != 2
            or nodes[object_constructor[0]].value != ("store.engine.krkr", "KirikiriStorage")
            or nodes[object_constructor[1]].kind != "tuple" or nodes[object_constructor[1]].children):
        return None
    key, speed = (nodes[i] for i in arguments.items)
    if (key.kind, key.value, speed.kind, speed.value) == ("unicode", "speed", "unicode", found[1]):
        return speed.value
    return None


# Exact immutable statement-list nodes from the two audited English RPYC members.
RESIDUAL_HISTORIES = {
    EXACT_PAUSE: (21656, 21683, 21701, 21725, 21747),
    EXACT_TAB: (38072, 38099, 38117, 38141),
}
RESIDUAL_ACTOR_SHA256 = 'ffdf11e8d76f5ed64356c1de7c19b4ec6620549d5c9cd30f4bf69acaf10274ba'


def plain_pause_tag(graph, node_id, dictionaries):
    nodes = graph.nodes
    if not exact_class(graph, nodes[node_id], 'UserStatement'):
        return False
    record = _attributes(graph, node_id, dictionaries)
    if not record or not record[2] or not {'line', 'parsed'} <= record[1].keys():
        return False
    dictionary, attrs, _ = record
    line_id, line_edge = attrs['line']
    parsed_id, parsed_edge = attrs['parsed']
    line, parsed = nodes[line_id], nodes[parsed_id]
    if (line.kind != 'unicode' or line.value != '_krkr tag *'
            or graph.incoming[line_id] != [(dictionary, line_edge)]
            or graph.incoming[parsed_id] != [(dictionary, parsed_edge)]):
        return False
    command = children(parsed, 'tuple', 2)
    if not command or tuple(nodes[i].value for i in children(nodes[command[0]], 'tuple', 2)) != ('_krkr', 'tag'):
        return False
    operands = children(nodes[command[1]], 'tuple', 2)
    if not operands:
        return False
    token, storage = (nodes[i] for i in operands)
    constructor = children(storage, 'newobj', 2)
    if (token.kind != 'unicode' or token.value != '*' or not constructor or storage.items_applied
            or nodes[constructor[0]].value != ('store.engine.krkr', 'KirikiriStorage')
            or nodes[constructor[1]].kind != 'tuple' or nodes[constructor[1]].children
            or storage.state is None):
        return False
    state = nodes[storage.state]
    return state.kind == 'dict' and not state.children and not state.items


def witnessed_speaker(graph, history, block_id, slot, dictionaries):
    first = slot + 1 - len(history)
    block = graph.nodes[block_id]
    if (first < 0 or tuple(block.children[first:slot+1]) != history
            or any(graph.incoming[node_id] != [(block_id, pos)] for pos, node_id in enumerate(history, first))):
        raise FormatError('statement_scope', 'The exact Sona-Nyl statement history changed')
    marker = statement(graph, history[0], dictionaries)
    actor = SPEAKER.fullmatch(marker[1][0]) if marker is not None and marker[0] == 'text' else None
    pause = len(history) == 5
    if (actor is None or sha256(actor[1].encode('utf-8')).hexdigest() != RESIDUAL_ACTOR_SHA256
            or statement(graph, history[1], dictionaries) != ('newline', None)
            or delay_speed(graph, history[2], dictionaries) != ('x6' if pause else 'x3')
            or (pause and not plain_pause_tag(graph, history[3], dictionaries))):
        raise FormatError('statement_scope', 'The exact Sona-Nyl speaker witness changed')
    return actor[1]


def tab_shape(value):
    if (type(value) is not str or not value.endswith('\t') or value.count('\t') != 1
            or value[:-1].rstrip() != value[:-1] or control_shape(value[:-1], False) != ()):
        return None
    return ('literal-trailing-tab',)


# These exact local English graph positions stem from the immutable archive recipe.
PROMPT_VARIANTS = {
    'sona-krkr-7.5.3.22090809-select-caption-1205': ('sona-krkr-7.5.3.22090809-py2-caret-v2', ((19499, 35, 940),)),
    'sona-krkr-7.5.3.22090809-select-caption-1308': ('sona-krkr-7.5.3.22090809-py2-caret-v2', ((13365, 35, 637),)),
    'sona-krkr-7.5.3.22090809-select-caption-1405': ('sona-krkr-7.5.3.22090809-py2-caret-v2', ((22818, 35, 1096),)),
    'sona-krkr-7.5.3.22090809-select-caption-1504': ('sona-krkr-7.5.3.22090809-py2-caret-v2', ((8363, 35, 400),)),
    'sona-krkr-7.5.3.22090809-select-caption-1606': ('sona-krkr-7.5.3.22090809-py2-pacing-angle-v3', ((6513, 35, 311),)),
    'sona-krkr-7.5.3.22090809-select-caption-macro_door': ('sona-krkr-7.5.3.22090809-py2-plain-v1', ((453, 133, 11), (730, 486, 9))),
}
PROMPT_PREFIX = '_krkr tag select caption:'


def prompt_target_shape(value):
    return ('menu-prompt',) if control_shape(value, False) == () and len(value) <= 256 and value == value.strip() else None


def prompt_assert(valid):
    if not valid:
        raise FormatError('statement_scope', 'The exact Sona-Nyl option prompt structure changed')


def prompt_pair(graph, node_id):
    pair = children(graph.nodes[node_id], 'tuple', 2)
    prompt_assert(bool(pair))
    return pair


def exact_prompt(graph, witness, dictionaries):
    node_id, block, offset = witness
    nodes = graph.nodes
    prompt_assert(node_id < len(nodes) and block < len(nodes))
    prompt_assert(nodes[block].kind == 'list' and offset < len(nodes[block].children)
                  and nodes[block].children[offset] == node_id and graph.incoming[node_id] == [(block, offset)]
                  and exact_class(graph, nodes[node_id], 'UserStatement'))
    record = _attributes(graph, node_id, dictionaries)
    prompt_assert(record and record[2] and {'line', 'parsed'} <= record[1].keys())
    dictionary, fields, _ = record
    line_id, line_edge = fields['line']
    parsed_id, parsed_edge = fields['parsed']
    prompt_assert(graph.incoming[line_id] == [(dictionary, line_edge)]
                  and graph.incoming[parsed_id] == [(dictionary, parsed_edge)])
    command, operand = prompt_pair(graph, parsed_id)
    verb, noun = prompt_pair(graph, command)
    prompt_assert(tuple(nodes[i].value for i in (verb, noun)) == ('_krkr', 'tag'))
    tag_id, store_id = prompt_pair(graph, operand)
    prompt_assert(nodes[tag_id].kind == 'unicode' and nodes[tag_id].value == 'select')
    store = nodes[store_id]
    prompt_assert(store.kind == 'newobj' and store.items_applied and len(store.items) == 2
                  and len(store.children) == 2 and store.state is not None)
    constructor, args = store.children
    state = nodes[store.state]
    prompt_assert(nodes[constructor].value == ('store.engine.krkr', 'KirikiriStorage')
                  and nodes[args].kind == 'tuple' and not nodes[args].children
                  and state.kind == 'dict' and not state.children and not state.items)
    key_id, value_id = store.items
    key, value, line = nodes[key_id], nodes[value_id], nodes[line_id]
    prompt_assert(graph.incoming[operand] == [(parsed_id, 1)] and graph.incoming[store_id] == [(operand, 1)]
                  and graph.incoming[key_id] == [(store_id, -2)] and graph.incoming[value_id] == [(store_id, -3)])
    prompt_assert(key.kind == 'unicode' and key.value == 'caption' and value.kind == line.kind == 'unicode'
                  and prompt_target_shape(value.value) is not None
                  and line.value == PROMPT_PREFIX + json.dumps(value.value, ensure_ascii=False))
    return value.value, Span((value.start, value.stop), (line.start, line.stop))


def unicode_instruction(value):
    encoded = value.encode('utf8')
    return b'X' + struct.pack('<I', len(encoded)) + encoded


class SonaKrkrDialogue:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        self.configuration(config)

    @staticmethod
    def configuration(config):
        selected = capture_config(config)
        if selected['variant'] not in (*PROMPT_VARIANTS, VARIANT, CARET_VARIANT, ANGLE_VARIANT, DELAY_VARIANT, EXACT_PAUSE, EXACT_TAB):
            raise FormatError('config', 'Select the exact Sona-Nyl scenario statement variant')
        return selected

    def parse(self, raw, config):
        config = self.configuration(config)
        variant = config['variant']
        history, is_tab = RESIDUAL_HISTORIES.get(variant), variant == EXACT_TAB
        selected_prompts = PROMPT_VARIANTS.get(variant)
        baseline_variant = selected_prompts[0] if selected_prompts else DELAY_VARIANT if history else variant
        accepted_history = False
        frame = _frame(raw, FRAME)
        graph = parse_graph(frame.payload, self.cancellation, symbolic_items=True)
        _metadata(graph)
        dictionaries, units, spans = {}, [], []
        top = graph.nodes[graph.root].children[1]
        for label_slot, label_id in enumerate(graph.nodes[top].children):
            label = graph.nodes[label_id]
            self.cancellation.check()
            if (not exact_class(graph, label, 'Label')
                    or graph.incoming[label_id] != [(top, label_slot)]):
                continue
            attrs = _attributes(graph, label_id, dictionaries)
            if attrs is None or 'block' not in attrs[1]:
                continue
            dictionary, values, exclusive = attrs
            block_id, block_slot = values['block']
            block = graph.nodes[block_id]
            if (not exclusive or block.kind != 'list'
                    or graph.incoming[block_id] != [(dictionary, block_slot)]):
                continue
            speaker, pending_newline = None, False
            after_delay = False
            for slot, node_id in enumerate(block.children):
                self.cancellation.check()
                audited_target = history is not None and node_id == history[-1]
                item = (statement(graph, node_id, dictionaries, literal_tab=audited_target and is_tab)
                        if graph.incoming[node_id] == [(block_id, slot)] else None)
                if audited_target:
                    if item is None or item[0] != 'text':
                        raise FormatError('statement_scope', 'The exact Sona-Nyl statement changed')
                    speaker = witnessed_speaker(graph, history, block_id, slot, dictionaries)
                    pending_newline = False
                    accepted_history = True
                if item is None:
                    if (baseline_variant == DELAY_VARIANT and speaker is not None and not pending_newline and not after_delay
                            and graph.incoming[node_id] == [(block_id, slot)]
                            and delay_speed(graph, node_id, dictionaries) is not None):
                        after_delay = True
                        continue
                    speaker, pending_newline, after_delay = None, False, False
                    continue
                role, data = item
                if after_delay and role != 'text':
                    speaker, pending_newline = None, False
                after_delay = False
                if role == 'newline':
                    if not pending_newline:
                        speaker = None
                    pending_newline = False
                    continue
                source, span = data
                marker = SPEAKER.fullmatch(source)
                if marker is not None and control_shape(marker[1], False) is not None:
                    speaker, pending_newline = marker[1], True
                    continue
                allowed = tab_shape(source) if audited_target and is_tab else selected_shape(source, baseline_variant)
                if audited_target and allowed is None:
                    raise FormatError('statement_scope', 'The exact Sona-Nyl statement changed')
                if allowed is not None:
                    if len(units) >= MAX_UNITS:
                        raise FormatError('limit', 'Scenario has too many editable statements')
                    units.append(Unit(f'statement-{node_id:06d}', source,
                                      speaker=None if pending_newline else speaker, order=len(units)))
                    spans.append(span)
                speaker, pending_newline = None, False
        if history and not accepted_history:
            raise FormatError('statement_scope', 'The exact Sona-Nyl statement history is absent')
        if selected_prompts:
            for witness in selected_prompts[1]:
                if len(units) >= MAX_UNITS:
                    raise FormatError('limit', 'Scenario has too many editable statements')
                source, span = exact_prompt(graph, witness, dictionaries)
                units.append(Unit(f'choice-caption-{witness[0]:06d}', source, order=len(units)))
                spans.append(span)
        return Document(FORMAT, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        config = self.configuration(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Scenario export requires its parsed document and targets')
        baseline = self.parse(document.raw, config)
        if not _same(document, baseline):
            raise FormatError('snapshot', 'Scenario projection changed before export')
        targets = {}
        variant = config['variant']
        tab_key = f'statement-{RESIDUAL_HISTORIES[EXACT_TAB][-1]:06d}' if variant == EXACT_TAB else None
        selected_prompts = PROMPT_VARIANTS.get(variant)
        baseline_variant = (selected_prompts[0] if selected_prompts else
                            DELAY_VARIANT if variant in RESIDUAL_HISTORIES else variant)
        sources = {u.key: u.source for u in baseline.units}
        characters = 0
        for key, value in translations.items():
            self.cancellation.check()
            if type(key) is not str or key not in sources or key in targets:
                raise FormatError('target', 'Only admitted statement text can be replaced')
            if selected_prompts and key.startswith('choice-caption-'):
                shape, original_shape = prompt_target_shape(value), prompt_target_shape(sources[key])
            elif key == tab_key:
                shape, original_shape = tab_shape(value), tab_shape(sources[key])
            else:
                shape = selected_shape(value, baseline_variant)
                original_shape = selected_shape(sources[key], baseline_variant)
            if shape is None or shape != original_shape:
                raise FormatError('control', 'Scenario targets must preserve literal caret boundaries')
            characters += len(value)
            if characters > MAX_PICKLE:
                raise FormatError('limit', 'Scenario target text exceeds its aggregate bound')
            targets[key] = value
        if not _same(document, baseline):
            raise FormatError('snapshot', 'Scenario projection changed while collecting targets')
        frame = _frame(baseline.raw, FRAME)
        replacements, expected = [], []
        size = len(frame.payload)
        for unit, span in zip(baseline.units, baseline.state, strict=True):
            self.cancellation.check()
            value = targets.get(unit.key, unit.source)
            expected.append(replace(unit, source=value))
            if value == unit.source:
                continue
            quoted = (json.dumps(value[:-1], ensure_ascii=False)[:-1] + '\t"'
                      if unit.key == tab_key else json.dumps(value, ensure_ascii=False))
            try:
                caption = selected_prompts and unit.key.startswith('choice-caption-')
                parsed_value = value if caption else quoted
                command = (PROMPT_PREFIX if caption else '_krkr text ') + quoted
                for (start, stop), field in ((span.expression, parsed_value), (span.source_line, command)):
                    encoded = unicode_instruction(field)
                    size += len(encoded) - (stop - start)
                    if size > MAX_PICKLE:
                        raise FormatError('limit', 'Scenario replacement exceeds its native size bound')
                    replacements.append((start, stop, encoded))
            except UnicodeError as error:
                raise FormatError('target', 'Scenario targets require valid Unicode') from error
        if not replacements:
            return baseline.raw
        chunks, offset = [], 0
        for start, stop, encoded in sorted(replacements):
            if offset > start or frame.payload[start:start + 1] != b'X':
                raise FormatError('statement_alias', 'Scenario text spans overlap or changed instruction type')
            chunks.extend((frame.payload[offset:start], encoded))
            offset = stop
        chunks.append(frame.payload[offset:])
        active = zlib.compress(b''.join(chunks), 9)
        header = (_RPC2 + struct.pack('<III', 1, 46, len(frame.inactive))
                  + struct.pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12))
        result = header + frame.inactive + active + frame.trailer
        if len(result) > MAX_BYTES or self.parse(result, config).units != tuple(expected):
            raise FormatError('verification', 'Scenario edit altered the native text or speaker projection')
        return result
