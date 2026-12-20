# SPDX-License-Identifier: GPL-3.0-only
"""Bounded paired source and RPC2 fields from the installed Highway release."""
import ast
from dataclasses import dataclass
from hashlib import md5
import json
import re
from struct import pack
from zlib import compress

from scriptneko.sdk import Cancellation
from .compiled import _frame, _inflate
from .compiled_graph import parse_graph
from .compiled_ui import attrs, our_life_scalar, symbol
from .highway_ui import DIALECT


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Projection:
    node: object
    fields: dict


def title_call(expression):
    require((isinstance(expression, ast.Call) and isinstance(expression.func, ast.Name) and expression.func.id == "__"), "Native Highway alert structure or paired source changed")
    require((not expression.keywords and len(expression.args) == 1), "Native Highway alert structure or paired source changed")
    literal, = expression.args
    require((isinstance(literal, ast.Constant) and isinstance(literal.value, str)), "Native Highway alert structure or paired source changed")
    return literal


def unary(expression):
    return title_call(ast.parse(expression, mode="eval").body)


def expression_fields(graph, member):
    if member == "options.rpyc":
        candidates = []
        for i, node in enumerate(graph.nodes):
            leaf = our_life_scalar(graph, i)
            if leaf is None:
                continue
            _, file, line, python = (graph.nodes[j].value for j in graph.nodes[node.children[1]].children)
            if (file, line, python) != ("game/options.rpy", 5, 3):
                continue
            parent, field = i, "config.name"
            (state, state_index), = [(j, slot) for j, slot in graph.incoming[parent] if slot == 1]
            require((graph.nodes[state].kind == "tuple" and graph.nodes[state].children[state_index] == parent), "Native Highway alert structure or paired source changed")
            (pycode, edge), = graph.incoming[state]
            require((edge == -1 and symbol(graph, pycode) == ("renpy.ast", "PyCode")), "Native Highway alert structure or paired source changed")
            (dictionary, pos), = graph.incoming[pycode]
            defines = [j for j, item in enumerate(graph.nodes) if symbol(graph, j) == ("renpy.ast", "Define")
                       and (properties := attrs(graph, j)) and properties.get("code") == (pycode, pos)
                       and graph.nodes[properties["varname"][0]].value == "name"
                       and graph.nodes[properties["store"][0]].value == "store.config"]
            require((len(defines) == 1), "Native Highway alert structure or paired source changed")
            candidates.append(Projection(graph.nodes[leaf], {field: unary(graph.nodes[leaf].value)}))
        require((len(candidates) == 1), "Native Highway alert structure or paired source changed")
        return candidates
    require((member == "MelanieKit.rpyc"), "Native Highway alert structure or paired source changed")
    body = []
    for i, code in enumerate(graph.nodes):
        if symbol(graph, i) != ("renpy.ast", "PyCode"):
            continue
        node = graph.nodes[code.state]
        scalar = graph.nodes[node.children[1]]
        if scalar.kind != "unicode" or "alertViewTitle=" not in scalar.value or "lewdDependsMin" not in scalar.value:
            continue
        require((graph.incoming[node.children[1]] == [(code.state, 1)]), "Native Highway alert structure or paired source changed")
        calls = [call for call in ast.walk(ast.parse(scalar.value)) if isinstance(call, ast.Call)
                 and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name)
                 and (call.func.value.id, call.func.attr) == ("renpy", "call_screen")
                 and len(call.args) == 1 and isinstance(call.args[0], ast.Constant) and call.args[0].value == "alertView"]
        call, = calls
        kwargs = {kw.arg: kw.value for kw in call.keywords}
        require((tuple(kwargs) == ("message", "yes_action", "no_action", "alertViewTitle", "alertViewWidth")), "Native Highway alert structure or paired source changed")
        message = kwargs["message"]
        require((isinstance(message, ast.BinOp) and isinstance(message.op, ast.Mod) and isinstance(message.right, ast.Tuple)), "Native Highway alert structure or paired source changed")
        require(([ast.unparse(value) for value in message.right.elts] == [
            "config.name", "config.version", "lewdDependsMin", "lewdVersion", "config.name"]), "Native Highway alert structure or paired source changed")
        body.append(Projection(scalar, {"compatibility.body": title_call(message.left),
                                       "compatibility.title": title_call(kwargs["alertViewTitle"])}))
    require((len(body) == 1), "Native Highway alert structure or paired source changed")
    defaults = []
    for i, node in enumerate(graph.nodes):
        if symbol(graph, i) != ("renpy.sl2.slast", "SLScreen"):
            continue
        vals = attrs(graph, i)
        if graph.nodes[vals["name"][0]].value != "alertView":
            continue
        param_id, pos = vals["parameters"]
        require((symbol(graph, param_id) == ("renpy.ast", "ParameterInfo") or (
            symbol(graph, param_id) == ("renpy.parameter", "ParameterInfo"))), "Native Highway alert structure or paired source changed")
        require((graph.incoming[param_id] == [(node.state, pos)]), "Native Highway alert structure or paired source changed")
        params = attrs(graph, param_id)
        list_id, _ = params["parameters"]
        pairs = [(pair, graph.nodes[pair].children) for pair in graph.nodes[list_id].children]
        require(([graph.nodes[value[0]].value for _, value in pairs] == [
            "message", "yes_action", "no_action", "alertViewTitle", "alertViewWidth"]), "Native Highway alert structure or paired source changed")
        pair, (_, scalar_id) = pairs[3]
        require((graph.incoming[scalar_id] == [(pair, 1)]), "Native Highway alert structure or paired source changed")
        value = graph.nodes[scalar_id]
        defaults.append(Projection(value, {"alert.default_title": unary(value.value)}))
    require((len(defaults) == 1), "Native Highway alert structure or paired source changed")
    return [*body, *defaults]


def native_literal(program, literal):
    raw = program.encode("utf-8")
    indices = [0]
    for line in raw.splitlines(keepends=True):
        indices.append(indices[-1] + len(line))
    start = indices[literal.lineno - 1] + literal.col_offset
    end = indices[literal.end_lineno - 1] + literal.end_col_offset
    return start, end, raw[start:end]


def source_digest(raw):
    return md5(raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n"), usedforsecurity=False).digest()


def take_fields(compiled, member, *, verify_twins=True):
    frame = _frame(compiled, DIALECT)
    if verify_twins:
        require((_inflate(frame.inactive)[0] == frame.payload), "Native Highway alert structure or paired source changed")
    graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
    return frame, expression_fields(graph, member)


def splice(value, pairs):
    at = 0
    chunks = []
    for start, stop, replacement in sorted(pairs):
        require((at <= start < stop <= len(value)), "Native Highway alert structure or paired source changed")
        chunks.extend((value[at:start], replacement))
        at = stop
    return b"".join([*chunks, value[at:]])


def wire_text(raw):
    require((len(raw) <= 48 * 1024), "Native Highway alert structure or paired source changed")
    return b"X" + pack("<I", len(raw)) + raw


def source_spans(source, projections):
    spans = {}
    for projection in projections:
        for key, literal in projection.fields.items():
            _, _, old = native_literal(projection.node.value, literal)
            if key == "config.name":
                start = source.index(b"define config.name = __(")
                start = source.index(old, start)
                require((source[start - 3:start] == b"__("), "Native Highway alert structure or paired source changed")
            elif key == "alert.default_title":
                start = source.index(b"screen alertView(")
                start = source.index(b"alertViewTitle=__(", start)
                start = source.index(old, start)
            elif key == "compatibility.title":
                start = source.index(b"alertViewTitle=__(")
                start = source.index(old, start)
            else:
                require((key == "compatibility.body"), "Native Highway alert structure or paired source changed")
                operands = source.index(b"config.name, config.version, lewdDependsMin, lewdVersion, config.name")
                anchor = source.rindex(b"renpy.call_screen(", max(0, operands - 4_096), operands)
                start = source.index(b"message=__(", anchor)
                start = source.index(old, start)
            require((source[start:start + len(old)] == old), key)
            spans[key] = (start, start + len(old))
    return spans


def literal_bytes(old, value):
    """Preserve physical lines in a native paired edit, including multiline literals."""
    lines = re.findall(rb"\r\n|\r|\n", old)
    parts = value.split("\n")
    if len(parts) != len(lines) + 1 or "\r" in value:
        raise ValueError("Preserve line breaks in this packed string")
    if not lines:
        return json.dumps(value, ensure_ascii=False).encode("utf-8")
    encoded = [json.dumps(part, ensure_ascii=False)[1:-1].encode("utf-8") for part in parts]
    body = b"".join(segment + ending for segment, ending in zip(encoded, [*lines, b""], strict=True))
    return b'"""' + body + b'"""'


def render_payload(payload, projections, edits):
    encoded = {}
    program_patches = []
    for projection in projections:
        node = projection.node
        require((payload[node.start:node.stop] == wire_text(node.value.encode("utf-8"))), "Native Highway alert structure or paired source changed")
        field_patches = []
        for key, literal in projection.fields.items():
            start, stop, old = native_literal(node.value, literal)
            replacement = old if edits[key] == literal.value else literal_bytes(old, edits[key])
            require((ast.literal_eval(replacement.decode("utf-8")) == edits[key]), "Native Highway alert structure or paired source changed")
            encoded[key] = replacement
            field_patches.append((start, stop, replacement))
        program = splice(node.value.encode("utf-8"), field_patches)
        program_patches.append((node.start, node.stop, wire_text(program)))
    return splice(payload, program_patches), encoded


def paired_fields(source, compiled, name):
    frame, active = take_fields(compiled, name, verify_twins=False)
    require((source_digest(source) == frame.trailer), "Native Highway alert structure or paired source changed")
    inactive = _inflate(frame.inactive)[0]
    inactive_projections = expression_fields(parse_graph(inactive, Cancellation(), symbolic_items=True), name)
    before_spans = source_spans(source, active)
    current = {key: item.value for row in active for key, item in row.fields.items()}
    require(current == {key: item.value for row in inactive_projections for key, item in row.fields.items()},
            "Both native slots must contain the same alert fields")
    return frame, active, inactive, inactive_projections, before_spans, current


def prepare_pair(source, compiled, name, *, existing_active_edit=None, targets):
    frame, active_projections, inactive, inactive_projections, before_spans, current = paired_fields(source, compiled, name)
    edits = {**current, **targets}
    require((edits.keys() == current.keys()), "Native Highway alert structure or paired source changed")
    new_inactive, encoded = render_payload(inactive, inactive_projections, edits)
    if existing_active_edit is None:
        new_active, encoded_active = render_payload(frame.payload, active_projections, edits)
    else:
        active_frame, active_projections = take_fields(existing_active_edit, name, verify_twins=False)
        require((active_frame.trailer == frame.trailer and active_frame.inactive == frame.inactive), "Native Highway alert structure or paired source changed")
        new_active, encoded_active = render_payload(active_frame.payload, active_projections, edits)
    require(encoded_active == encoded, "Native slots must use the same source spelling for the translated literals")
    new_rpy = splice(source, [(*before_spans[key], replacement) for key, replacement in encoded.items()])
    require((re.findall(rb"\r\n|\r|\n", source) == re.findall(rb"\r\n|\r|\n", new_rpy)), "Native Highway alert structure or paired source changed")
    inactive, active = compress(new_inactive, 9), compress(new_active, 9)
    new_rpyc = (b"RENPY RPC2" + pack("<III", 1, 46, len(inactive))
                + pack("<III", 2, 46 + len(inactive), len(active)) + bytes(12)
                + inactive + active + source_digest(new_rpy))
    return new_rpy, new_rpyc, edits


