# SPDX-License-Identifier: GPL-3.0-only
"""Exact Analogue terminal output literals in the original legacy RPYC graph."""
import ast
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
from struct import pack
from textwrap import dedent
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .analogue_message_pages import message_frame
from .compiled import ADDED_LEGACY_VARIANT, CompiledRpycLiterals, _controls, _same, _text_name
from .compiled_editable import configuration, targets
from .compiled_graph import parse_graph
from .compiled_ui import symbol

FORMAT = 'vn_renpy_container:analogue-terminal-output'
VARIANT = 'analogue-terminal-output-and-existing-dialogue-v1'
WITH_SUFFIX = 'analogue-terminal-output-with-display-percent-v2'
WITH_STATUS = 'analogue-terminal-output-with-display-status-v3'
WITH_ACTOR_TEXT = 'analogue-terminal-output-with-actor-text-v4'
WITH_RESULTS = 'analogue-terminal-output-with-composed-results-v5'
WITH_QUEUE = 'analogue-terminal-output-with-scripted-display-queue-v6'
WITH_QUEUE_TAIL = 'analogue-terminal-output-with-complete-literal-queue-v7'
WITH_OUTFIT = 'analogue-terminal-output-with-outfit-display-v8'
OUTFIT_SIGNATURE = '1abe0a308460e782b2d222db8660fb870a2b8bf2e85a2919e238b8872425e0cd'
QUEUE_TAIL_SIGNATURE = '2c65259a5feb84937bfff0d848be0d5668317e289f02c17bbb1c1baae855b876'
QUEUE_SIGNATURE = '38ab513222c732f0a893c649a0f15499404065a3634fbeed59419941cf021600'
RESULT_SIGNATURE = '76bfbb17b6c8fafc53bda59aa8ce1f2421e1a48fdafe8a28e2ce3cc885bbd251'
ACTOR_TEXT_SIGNATURE = '55535851cc47176654cacd7a8d85a290a879cad352db396e0faa1b1dd368724e'
ACTOR_TEXT_LINES = (457, 593, 624, 841, 846)
STATUS_SIGNATURE = '5824617a72c77fab3868df587a8d114d46b34c7c94d911b4f8580bdae7cb16fc'
STATUS_GROUPS = ((115,), (116,), (117,), (118,), (119, 120, 121, 122, 640),
                 (125,), (126,), (127,), (128,), (129,), (130,), (131,))
PERCENT_LINES = frozenset((243, 244))
PERCENT_SIGNATURE = '9f78e53191a032d3951ebb9787cf57290dceff7dea11b7b27820bfae7a01219c'
LEGACY = {'variant': ADDED_LEGACY_VARIANT}
TERMINAL_SIGNATURE = '80317c67439165e4940d1091ed65a8437ad908a4b4e83fd8528204e81b9ee85a'
KEY_MARKER = b'\x00bounded visible terminal cell\x00'


def require(condition, message):
    if not condition:
        raise FormatError('layout', message)


@dataclass(frozen=True)
class Cell:
    key: str
    start: int
    stop: int
    source: str
    display_percent: bool = False
    display_data: bool = False


@dataclass(frozen=True)
class NativeTerminal:
    source: str
    wire_start: int
    wire_stop: int
    cells: tuple
    signature: str


@dataclass(frozen=True)
class State:
    dialogue: Document
    terminal: NativeTerminal


def source_leaf(graph, payload):
    found = []
    for pos, node in enumerate(graph.nodes):
        if symbol(graph, pos) != ('renpy.ast', 'PyCode'):
            continue
        state = graph.nodes[node.state]
        require(state.kind == 'tuple' and len(state.children) == 4, 'Unknown legacy PyCode state')
        leaf_index = state.children[1]
        leaf = graph.nodes[leaf_index]
        value = _text_name(leaf)
        if not value or 'def parse_terminal(' not in value:
            continue
        require(graph.incoming[leaf_index] == [(node.state, 1)] and leaf.kind == 'unicode'
                and payload[leaf.start:leaf.start+1] == b'X' and value.isascii() and len(value) <= 128*1024,
                'Expected exclusive ASCII-encoded Analogue terminal source')
        found.append((leaf, value))
    require(len(found) == 1, 'Expected one native terminal output function owner')
    return found[0]


def cell_controls(value, display_percent):
    if not display_percent:
        return _controls(value)
    if (not value.endswith('%') or value.count('%') != 1 or not 1 < len(value) <= 4096
            or any(not (0x20 <= ord(char) < 0xD800 or 0xE000 <= ord(char) <= 0xFFFF) for char in value)):
        return None
    controls = _controls(value[:-1])
    if controls is None or controls[0] or not controls[1]:
        return None
    return controls


def display_controls(value):
    controls = _controls(value)
    if (controls is None or controls[0] or not controls[1] or not 0 < len(value) <= 4096
            or any(not (0x20 <= ord(char) < 0xD800 or 0xE000 <= ord(char) <= 0xFFFF) for char in value)):
        return None
    return controls


def status_cells(module, calls, offsets):
    by_line = {}
    for statement in ast.walk(module):
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            continue
        target, = statement.targets
        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id == 'subsystems':
            require(isinstance(statement.value, ast.Dict), 'Expected a terminal subsystem data row')
            for field, value in zip(statement.value.keys, statement.value.values, strict=True):
                if isinstance(field, ast.Constant) and field.value == 'description':
                    require(statement.lineno not in by_line, 'Duplicate terminal status definition')
                    by_line[statement.lineno] = value
        if statement.lineno == 640:
            require(isinstance(target, ast.Subscript) and isinstance(target.value, ast.Subscript)
                    and isinstance(target.value.value, ast.Name) and target.value.value.id == 'subsystems'
                    and isinstance(target.slice, ast.Constant) and target.slice.value == 'description',
                    'Expected the preserved terminal status reset')
            by_line[statement.lineno] = statement.value
    require(set(by_line) == {line for group in STATUS_GROUPS for line in group}, 'Unexpected terminal status sources')
    cells = []
    for group in STATUS_GROUPS:
        for line in group:
            cells.append((f'terminal-status-{group[0]}', by_line[line]))
    visible, = (call for call in calls if call.lineno == 272)
    first, = visible.args
    require(isinstance(first, ast.BinOp) and isinstance(first.op, ast.Add) and isinstance(first.left, ast.List)
            and len(first.left.elts) == 3, 'Expected the precise terminal list prefix source')
    cells.extend((f'terminal-list-prefix-{i}', value) for i, value in enumerate(first.left.elts[:2]))
    outcome = []
    for key, value in cells:
        require(isinstance(value, ast.Constant) and type(value.value) is str and value.lineno == value.end_lineno
                and display_controls(value.value) is not None, 'Unexpected terminal status caption structure')
        offset = offsets[value.lineno - 1]
        outcome.append(Cell(key, offset+value.col_offset, offset+value.end_col_offset, value.value, display_data=True))
    require(len(outcome) == 18, 'Unexpected terminal status source span count')
    return outcome


def actor_text_cells(calls, offsets):
    cells = []
    for line in ACTOR_TEXT_LINES:
        call, = (call for call in calls if call.lineno == line)
        argument, = call.args
        require(isinstance(argument, ast.BinOp) and isinstance(argument.op, ast.Add)
                and isinstance(argument.left, ast.BinOp) and isinstance(argument.left.op, ast.Add),
                'Expected a bounded terminal sentence with an actor operand')
        actor = argument.left.right
        require(isinstance(actor, ast.Subscript) and isinstance(actor.value, ast.Name)
                and actor.value.id == 'CHARACTERS', 'Expected the original terminal actor lookup')
        for index, part in enumerate((argument.left.left, argument.right)):
            require(isinstance(part, ast.Constant) and type(part.value) is str
                    and part.lineno == part.end_lineno == line and display_controls(part.value) is not None,
                    'Unexpected terminal actor sentence fragment')
            offset = offsets[line - 1]
            cells.append(Cell(f'terminal-actor-{line}-{index}', offset+part.col_offset,
                              offset+part.end_col_offset, part.value, display_data=True))
    return cells


# Finite output argument paths. Indices refer only to leaves under literal addition.
RESULT_OUTPUTS = {
    477: {0: 'download-prefix', 2: 'download-prompt'},
    480: {0: 'download-prefix', 2: 'download-prompt'},
    592: {0: 'transfer-active-prefix', 2: 'transfer-active-context'},
    600: {0: 'transfer-inactive-prefix', 2: 'transfer-inactive-context'},
    618: {0: 'transfer-active-prefix', 2: 'transfer-active-context'},
    623: {0: 'transfer-inactive-prefix', 2: 'transfer-inactive-context'},
    630: {0: 'missing-operand-prefix'},
    687: {0: 'subsystem-rejected-prefix', 2: 'subsystem-rejected-suffix'},
    838: {0: 'disable-subsystem-prefix'},
}
RESULT_DESCRIPTIONS = {
    636: {0: 'paired-core-prefix', 4: 'paired-core-suffix'},
    638: {0: 'single-core-prefix'},
}
RESULT_PROMPT_TAILS = {'terminal-result-download-prompt': ' (Yes/No/Abort)'}


def result_leaves(value):
    if isinstance(value, (ast.BinOp, ast.List)):
        if isinstance(value, ast.List):
            return tuple(value.elts)
        require(isinstance(value.op, ast.Add), 'Expected the original output concatenation')
        return result_leaves(value.left) + result_leaves(value.right)
    return (value,)


def result_text_cells(module, calls, offsets):
    calls_by_line = {call.lineno: call for call in calls if call.lineno in RESULT_OUTPUTS}
    require(calls_by_line.keys() == RESULT_OUTPUTS.keys(), 'Expected the exact reviewed set of terminal outputs')
    descriptions = {node.lineno: node for node in ast.walk(module)
                    if isinstance(node, ast.Assign) and node.lineno in RESULT_DESCRIPTIONS}
    require(descriptions.keys() == RESULT_DESCRIPTIONS.keys(), 'Expected the exact dynamic core descriptions')
    cells = []
    for groups, parents in ((RESULT_OUTPUTS, calls_by_line), (RESULT_DESCRIPTIONS, descriptions)):
        for line, keys in groups.items():
            parent = parents[line]
            if isinstance(parent, ast.Call):
                root, = parent.args
            else:
                target, = parent.targets
                require(isinstance(target, ast.Subscript) and isinstance(target.value, ast.Subscript)
                        and isinstance(target.value.value, ast.Name) and target.value.value.id == 'subsystems'
                        and isinstance(target.slice, ast.Constant) and target.slice.value == 'description',
                        'Expected the reviewed display-only core description assignment')
                root = parent.value
            leaves = result_leaves(root)
            for position, key in keys.items():
                value = leaves[position]
                require(isinstance(value, ast.Constant) and type(value.value) is str
                        and value.lineno == value.end_lineno == line
                        and display_controls(value.value) is not None and any(ch.isalpha() for ch in value.value),
                        'Expected one readable authored result fragment')
                offset = offsets[line-1]
                cells.append(Cell('terminal-result-'+key, offset+value.col_offset,
                                  offset+value.end_col_offset, value.value, display_data=True))
    require(len(cells) == 19, 'Unexpected exact terminal output span count')
    return cells


def result_shape(value):
    leading = value[:len(value)-len(value.lstrip())]
    trailing = value[len(value.rstrip()):]
    stars = value.count('*')
    body = value.strip()
    return leading, trailing, stars, body.startswith('*'), body.endswith('*'), body.endswith(' *')


# Tuple keys name exact argument slots. A two-index slot is a list element or
# an addition operand as declared by the source node, never a different call.
QUEUE_OUTPUTS = {
    291: {(4,): 'notice-access', (5,): 'notice-liability', (6,): 'notice-statute',
          (12,): 'command-mode', (13,0): 'command-heading'},
    303: {(1,): 'checking-damage', (2,0): 'repair-in-progress'},
    309: {(0,): 'repair-complete', (4,): 'personality-heading'},
    322: {(1,): 'working'},
    342: {(1,): 'working', (3,0): 'disable-result-prefix', (3,2): 'disable-result-suffix'},
    361: {(1,): 'reactor-shutdown-warning', (4,): 'reactor-shutdown-start'},
    370: {(0,): 'reactor-disabled', (1,): 'reactor-low-power', (4,): 'reactor-power-transfer'},
    386: {(1,2): 'transfer-positive', (2,): 'prepare-transfer', (5,): 'transmitting'},
    388: {(1,): 'prepare-transfer', (4,): 'transmitting'},
    391: {(1,2): 'transfer-negative', (2,): 'prepare-transfer', (5,): 'transmitting'},
    815: {(1,): 'admin-accepted', (3,): 'system-error', (4,): 'recovery-prompt'},
}
QUEUE_LITERAL_TOKENS = {'terminal-queue-recovery-prompt': ('core1', ' (Y/N)')}


def queue_text_cells(owner, offsets):
    calls = sorted((call for call in ast.walk(owner) if isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name) and call.func.id == 'multi_buf'),
                   key=lambda call: call.lineno)
    require(len(calls) == 13 and {call.lineno for call in calls if call.lineno not in QUEUE_OUTPUTS} == {712, 848},
            'The authored terminal output queue changed')
    for call in calls:
        if call.lineno in (712, 848):
            require(len(call.args) == 1 and isinstance(call.args[0], ast.Starred)
                    and isinstance(call.args[0].value, ast.Name) and call.args[0].value.id == 'nb'
                    and not call.keywords, 'Expected the native result queue splice')
    cells = []
    for call in calls:
        if call.lineno not in QUEUE_OUTPUTS:
            continue
        require(not call.keywords, 'The reviewed terminal output queue uses no keywords')
        for position, suffix in QUEUE_OUTPUTS[call.lineno].items():
            slot = call.args[position[0]]
            if len(position) == 2:
                slot = result_leaves(slot)[position[1]]
            require(isinstance(slot, ast.Constant) and type(slot.value) is str
                    and slot.lineno == slot.end_lineno == call.lineno
                    and not '>' in slot.value and display_controls(slot.value) is not None
                    and any(ch.isalpha() for ch in slot.value), 'Expected a bounded authored terminal queue literal')
            left = offsets[slot.lineno-1]
            cells.append(Cell('terminal-queue-'+suffix,left+slot.col_offset,left+slot.end_col_offset,
                              slot.value,display_data=True))
    require(len(cells) == 29, 'Unexpected terminal output queue span count')
    return cells


def queue_shape(value):
    return result_shape(value), tuple(re.findall(r'[0-9]+',value))


TAIL_OUTPUTS = {
    (291,0,None): 'boot-banner',
    (291,11,None): 'startup-identification',
    (291,13,1): 'startup-command-details',
    (309,5,None): 'profile-bullet-one',
    (309,6,None): 'profile-bullet-two',
}


def tail_cells(owner, offsets):
    calls = {node.lineno:node for node in ast.walk(owner) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == 'multi_buf'}
    require(len(calls[291].args)==14 and len(calls[309].args)==7,
            'Expected the original startup and profile output lists')
    extra = []
    for (line,arg,index),suffix in TAIL_OUTPUTS.items():
        slot = calls[line].args[arg]
        if index is not None:
            require(isinstance(slot,ast.List) and len(slot.elts)==2,
                    'Expected the original two-cell startup display row')
            slot = slot.elts[index]
        require(isinstance(slot,ast.Constant) and type(slot.value) is str and slot.lineno==slot.end_lineno==line,
                'Expected the exact original terminal output operand')
        start = offsets[line-1]
        data = suffix!='boot-banner'
        require(terminal_controls(slot.value,Cell('',0,0,slot.value,display_data=data)) is not None,
                'Terminal output operand has unsupported controls')
        extra.append(Cell('terminal-queue-'+suffix,start+slot.col_offset,start+slot.end_col_offset,slot.value,display_data=data))
    return extra


def boot_frame(value):
    start, opening, middle = value.partition('{b}')
    text, closing, end = middle.partition('{/b}')
    require(opening and closing and text.strip() and not any(marker in text for marker in '{}[]'),
            'The startup banner must retain one simple bold heading')
    return start,end


def output_sound_markers(source):
    body, = (node for node in ast.walk(ast.parse(dedent(source))) if isinstance(node,ast.FunctionDef)
             and node.name=='multi_buf')
    test = body.body[-1]
    require(isinstance(test,ast.If) and len(test.orelse)==1 and isinstance(test.orelse[0],ast.If)
            and isinstance(test.orelse[0].test,ast.UnaryOp) and isinstance(test.orelse[0].test.op,ast.Not),
            'Unknown terminal final-output sound checks')
    markers = []
    for compare in (test.test,test.orelse[0].test.operand):
        require(isinstance(compare,ast.Compare) and len(compare.ops)==1 and isinstance(compare.ops[0],ast.In)
                and len(compare.comparators)==1 and ast.unparse(compare.comparators[0])=='buf[-1]'
                and isinstance(compare.left,ast.Constant) and type(compare.left.value) is str,
                'Unknown final-output membership check')
        markers.append(compare.left.value)
    return tuple(markers)


def preserve_tail_controls(key, original, target, markers):
    if key=='terminal-queue-boot-banner':
        require(boot_frame(original)==boot_frame(target),'Preserve the startup build identification and timestamp')
    if key=='terminal-queue-startup-command-details':
        require(tuple(original==marker for marker in markers)==tuple(target==marker for marker in markers),
                'Preserve exact final row audio membership')
    if key=='terminal-queue-profile-bullet-two':
        require(tuple(marker in original for marker in markers)==tuple(marker in target for marker in markers),
                'Preserve final profile output audio membership')


def outfit_text_cells(module, owner, calls, offsets):
    declarations = [statement for statement in module.body if isinstance(statement, ast.Assign)
                    and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name)
                    and statement.targets[0].id == 'outfit_change']
    require(len(declarations) == 1 and isinstance(declarations[0].value, ast.Dict),
            'Expected the one authored outfit result table')
    table = declarations[0].value
    require(len(table.keys) == 2 and all(isinstance(key, ast.Constant) for key in table.keys)
            and tuple(key.value for key in table.keys) == ('M', 'D'), 'Keep the exact native outfit keys')
    call, = (item for item in calls if item.lineno == 797)
    leaves = result_leaves(call.args[0])
    require(len(leaves) == 3 and isinstance(leaves[0], ast.Constant) and isinstance(leaves[2], ast.Constant)
            and leaves[2].value == '!' and isinstance(leaves[1], ast.Subscript)
            and ast.unparse(leaves[1]) == 'outfit_change[key]', 'Expected the native outfit display concatenation')
    readers = [node for node in ast.walk(module) if isinstance(node, ast.Name)
               and node.id == 'outfit_change' and isinstance(node.ctx, ast.Load)]
    require(readers == [leaves[1].value], 'The outfit phrases must have only their reviewed display consumer')
    parents = {child: node for node in ast.walk(owner) for child in ast.iter_child_nodes(node)}
    ancestors = []
    cursor = call
    while cursor in parents:
        cursor = parents[cursor]
        ancestors.append(cursor)
    require(any(isinstance(node, ast.For) and ast.unparse(node.iter) == 'outfits.items()' for node in ancestors)
            and any(isinstance(node, ast.If) and ast.unparse(node.test) == "args[0] == 'change_outfit'"
                    for node in ancestors), 'The outfit result lost its exact game command route')
    fields = (('result', leaves[0]), ('maid', table.values[0]), ('detective', table.values[1]))
    outcome = []
    for identity, leaf in fields:
        require(isinstance(leaf, ast.Constant) and type(leaf.value) is str and leaf.lineno == leaf.end_lineno
                and display_controls(leaf.value) is not None, 'Unexpected outfit result caption structure')
        base = offsets[leaf.lineno-1]
        outcome.append(Cell('terminal-outfit-'+identity,base+leaf.col_offset,base+leaf.end_col_offset,
                            leaf.value,display_data=True))
    return outcome


def outfit_flags(source):
    helpers = {node.name: node for node in ast.walk(ast.parse(dedent(source))) if isinstance(node, ast.FunctionDef)}
    beep = helpers['beep'].body[-1]
    require(isinstance(beep,ast.If) and isinstance(beep.test,ast.BoolOp) and len(beep.test.values) == 2
            and isinstance(beep.test.values[1],ast.BoolOp),'Unknown terminal output sound flags')
    flags = []
    for predicate in beep.test.values[1].values:
        require(isinstance(predicate,ast.Compare) and isinstance(predicate.left,ast.Constant)
                and type(predicate.left.value) is str and len(predicate.ops)==len(predicate.comparators)==1
                and isinstance(predicate.ops[0],ast.In) and ast.unparse(predicate.comparators[0])=='buf[-1]',
                'Unknown terminal sound predicate')
        flags.append(predicate.left.value)
    output = helpers['multi_buf'].body[0]
    require(isinstance(output,ast.For) and isinstance(output.body[1],ast.If),'Unknown terminal wait decision')
    rapid = output.body[1].test
    require(isinstance(rapid,ast.Compare) and isinstance(rapid.left,ast.Constant)
            and ast.unparse(rapid.comparators[0])=='line' and isinstance(rapid.ops[0],ast.In),
            'Unknown terminal fast output marker')
    return tuple(dict.fromkeys((*flags,*output_sound_markers(source),rapid.left.value)))


def preserve_outfit_fields(source, cells, replacements):
    fields = {cell.key:cell.source for cell in cells if cell.key.startswith('terminal-outfit-')}
    expected = {'terminal-outfit-'+tail for tail in ('result','maid','detective')}
    require(fields.keys() == expected,'Expected the exact three native outfit display fields')
    target = fields | {key:value for key,value in replacements.items() if key in fields}
    actor = re.findall(r'\*[A-Za-z][A-Za-z-]+',fields['terminal-outfit-result'])
    require(len(actor)==1 and re.findall(r'\*[A-Za-z][A-Za-z-]+',target['terminal-outfit-result'])==actor,
            'Preserve the original source actor name')
    require(all(result_shape(value)==result_shape(fields[key]) and not any(ch in value for ch in '[]{}%><')
                for key,value in target.items()),'Keep terminal display controls and the original fragment boundaries')
    flags = outfit_flags(source)
    for key in ('terminal-outfit-maid','terminal-outfit-detective'):
        before,after = (values['terminal-outfit-result']+values[key]+'!' for values in (fields,target))
        require(tuple(flag in before for flag in flags)==tuple(flag in after for flag in flags),
                'Preserve native timing, sound and response marker behavior across the joined row')


def terminal_controls(value, cell):
    return display_controls(value) if cell.display_data else cell_controls(value, cell.display_percent)


def cells_in(source, with_suffix=False, with_status=False, with_actor_text=False, with_results=False, with_queue=False, with_tail=False, with_outfit=False):
    simplified = dedent(source)
    module = ast.parse(simplified)
    functions = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == 'parse_terminal']
    require(len(functions) == 1, 'Expected one native parse_terminal declaration')
    calls = sorted((node for node in ast.walk(functions[0]) if isinstance(node, ast.Call)
                   and isinstance(node.func, ast.Attribute) and node.func.attr == 'append'
                   and isinstance(node.func.value, ast.Name) and node.func.value.id == 'nb'),
                   key=lambda node: (node.lineno, node.col_offset))
    require(len(calls) == 205, 'Native terminal append site count differs')
    old_lines, new_lines = source.splitlines(keepends=True), simplified.splitlines(keepends=True)
    require(len(old_lines) == len(new_lines), 'Native terminal indentation changed structure')
    lines = []
    position = 0
    for old, new in zip(old_lines, new_lines, strict=True):
        require(old.endswith(new), 'Native terminal source line could not be mapped')
        lines.append(position + len(old) - len(new))
        position += len(old)
    result = []
    for ordinal, call in enumerate(calls):
        require(len(call.args) == 1 and not call.keywords, 'Unknown native terminal append arguments')
        argument, = call.args
        for cell_index, node in enumerate(argument.elts if isinstance(argument, (ast.Tuple, ast.List)) else (argument,)):
            if not isinstance(node, ast.Constant) or type(node.value) is not str:
                continue
            value = node.value
            display_percent = with_suffix and node.lineno in PERCENT_LINES and node is argument
            controls = cell_controls(value, display_percent)
            if controls is None or not controls[1] or not any(character.isalpha() for character in value):
                continue
            require(node.lineno == node.end_lineno, 'Unsupported multiline terminal literal')
            offset = lines[node.lineno - 1]
            result.append(Cell(f'terminal-{ordinal:03d}-cell-{cell_index:02d}', offset+node.col_offset,
                               offset+node.end_col_offset, value, display_percent))
    require(len(result) == (167 if with_suffix else 165)
            and sum(cell.display_percent for cell in result) == (2 if with_suffix else 0),
            'Native terminal editable cell count differs')
    if with_status:
        result.extend(status_cells(module, calls, lines))
    if with_actor_text:
        result.extend(actor_text_cells(calls, lines))
    if with_results:
        result.extend(result_text_cells(module, calls, lines))
    if with_queue:
        result.extend(queue_text_cells(functions[0], lines))
    if with_tail:
        result.extend(tail_cells(functions[0], lines))
    if with_outfit:
        result.extend(outfit_text_cells(module, functions[0], calls, lines))
    return tuple(result)


def splice(value, cells, replacements):
    parts = []
    start = 0
    for cell in sorted(cells, key=lambda cell: cell.start):
        require(start <= cell.start < cell.stop, 'Native terminal spans overlap')
        parts.extend((value[start:cell.start], replacements.get(cell.key, value[cell.start:cell.stop])))
        start = cell.stop
    parts.append(value[start:])
    return ''.join(parts)


def scan(raw, cancellation, with_suffix=False, with_status=False, with_actor_text=False, with_results=False, with_queue=False, with_tail=False, with_outfit=False):
    payload, trailer = message_frame(raw)
    graph = parse_graph(payload, cancellation, symbolic_items=True)
    try:
        wire, source = source_leaf(graph, payload)
        cells = cells_in(source, with_suffix, with_status, with_actor_text, with_results, with_queue, with_tail, with_outfit)
    except (IndexError, KeyError, SyntaxError, TypeError, ValueError) as error:
        raise FormatError('layout', 'Unsupported Analogue terminal source structure') from error
    canonical = splice(source, cells, {cell.key: KEY_MARKER.decode('ascii') + cell.key for cell in cells})
    return NativeTerminal(source, wire.start, wire.stop, cells, sha256(canonical.encode('ascii')).hexdigest()), payload, trailer


class AnalogueTerminalOutput:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()
        self.dialogue = CompiledRpycLiterals(self.cancellation)

    def validate_config(self, config):
        options = configuration(config)
        require(set(options) == {'variant'} and options['variant'] in (VARIANT, WITH_SUFFIX, WITH_STATUS, WITH_ACTOR_TEXT, WITH_RESULTS, WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT),
                'Select the exact Analogue terminal output profile')

    def parse(self, raw, config):
        self.validate_config(config)
        dialogue = self.dialogue.parse(raw, LEGACY)
        mode = config['variant']
        terminal, _, _ = scan(raw, self.cancellation, mode != VARIANT, mode in (WITH_STATUS, WITH_ACTOR_TEXT, WITH_RESULTS, WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT),
            mode in (WITH_ACTOR_TEXT, WITH_RESULTS, WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT), mode in (WITH_RESULTS, WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT), mode in (WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT), mode in (WITH_QUEUE_TAIL, WITH_OUTFIT), mode == WITH_OUTFIT)
        signature = {VARIANT: TERMINAL_SIGNATURE, WITH_SUFFIX: PERCENT_SIGNATURE, WITH_STATUS: STATUS_SIGNATURE, WITH_ACTOR_TEXT: ACTOR_TEXT_SIGNATURE, WITH_RESULTS: RESULT_SIGNATURE, WITH_QUEUE: QUEUE_SIGNATURE, WITH_QUEUE_TAIL: QUEUE_TAIL_SIGNATURE, WITH_OUTFIT: OUTFIT_SIGNATURE}[mode]
        require(terminal.signature == signature, 'Native terminal source differs outside inspected display cells')
        identities = {}
        for cell in terminal.cells:
            require(identities.setdefault(cell.key, cell.source) == cell.source,
                    'Repeated native terminal display slots differ')
        units = dialogue.units + tuple(Unit(key, source, order=len(dialogue.units)+index)
                                      for index, (key, source) in enumerate(identities.items()))
        return Document(self.format_id, raw, units, State(dialogue, terminal), dialogue.diagnostics)

    def render(self, document, replacements, config):
        require(type(document) is Document and document.format_id == self.format_id, 'Expected a native Analogue terminal document')
        baseline = self.parse(document.raw, config)
        require(_same(document, baseline), 'Original Analogue terminal snapshot differs')
        known = {unit.key: unit for unit in baseline.units}
        edits = targets(replacements, known)
        require(_same(document, baseline), 'Analogue terminal snapshot changed during target capture')
        cells = {cell.key: cell for cell in baseline.state.terminal.cells}
        if config['variant'] == WITH_OUTFIT:
            preserve_outfit_fields(baseline.state.terminal.source, cells.values(), edits)
        values = {}
        for key, cell in cells.items():
            target = edits.get(key, cell.source)
            if target == cell.source:
                continue
            controls = terminal_controls(target, cell)
            require(0 < len(target) <= 4096 and controls is not None and controls[1]
                    and controls[0] == terminal_controls(cell.source, cell)[0] and any(ch.isalpha() for ch in target)
                    and all(0x20 <= ord(ch) <= 0xFFFF or ch in '\n\r\t' for ch in target),
                    'Edited terminal field must retain native controls and bounded readable BMP text')
            if config['variant'] in (WITH_QUEUE_TAIL, WITH_OUTFIT) and cell.key in {
                    'terminal-queue-boot-banner','terminal-queue-startup-command-details','terminal-queue-profile-bullet-two'}:
                preserve_tail_controls(cell.key,cell.source,target,output_sound_markers(baseline.state.terminal.source))
            if cell.key.startswith('terminal-queue-'):
                fixed = QUEUE_LITERAL_TOKENS.get(cell.key, ())
                require('>' not in target and queue_shape(target) == queue_shape(cell.source)
                        and all(target.count(token) == cell.source.count(token) for token in fixed)
                        and (not fixed or target.endswith(fixed[-1])),
                        'Preserve terminal queue timing, numeric facts and original response keys')
            if cell.key.startswith('terminal-result-'):
                suffix = RESULT_PROMPT_TAILS.get(cell.key)
                require(result_shape(target) == result_shape(cell.source)
                        and (suffix is None or (target.endswith(suffix) and target.count(suffix) == 1)),
                        'Keep the original display marker spacing and literal terminal response keys')
            if cell.key.startswith('terminal-actor-'):
                require(target[0].isspace() == cell.source[0].isspace()
                        and target[-1].isspace() == cell.source[-1].isspace(),
                        'Preserve the native spacing around the terminal actor')
            value = json.dumps(target, ensure_ascii=True)
            values[key] = value if target.isascii() else 'u' + value
        output = self.dialogue.render(baseline.state.dialogue, {k: v for k, v in edits.items() if k not in cells}, LEGACY)
        if values:
            mode = config['variant']
            terminal, payload, trailer = scan(output, self.cancellation, mode != VARIANT, mode in (WITH_STATUS, WITH_ACTOR_TEXT, WITH_RESULTS, WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT),
            mode in (WITH_ACTOR_TEXT, WITH_RESULTS, WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT), mode in (WITH_RESULTS, WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT), mode in (WITH_QUEUE, WITH_QUEUE_TAIL, WITH_OUTFIT), mode in (WITH_QUEUE_TAIL, WITH_OUTFIT), mode == WITH_OUTFIT)
            source = splice(terminal.source, terminal.cells, values).encode('ascii')
            require(len(source) <= 128*1024, 'Edited terminal source exceeds the reviewed bound')
            wire = b'X' + pack('<I', len(source)) + source
            output = zlib.compress(payload[:terminal.wire_start] + wire + payload[terminal.wire_stop:], 9) + trailer
        fresh = self.parse(output, config)
        require(fresh.state.terminal.signature == baseline.state.terminal.signature and
                [(unit.key, unit.source) for unit in fresh.units if unit.key in cells] ==
                [(unit.key, edits.get(unit.key, unit.source)) for unit in baseline.units if unit.key in cells],
                'Native terminal edit failed fresh field or structure checks')
        require(_same(document, baseline), 'Analogue terminal snapshot changed during render')
        return output
