# SPDX-License-Identifier: GPL-3.0-only
"""Isolated literals with opaque commands spanning a language boundary."""
from .seven_days_static_literals import (
    StaticJapanese, StaticPackage, invalid, unwrap, available_guard_lines,
    literal, SPEAKER, CONDITION, SPACE, MAX_UNITS, TOKEN,
)
from .seven_days_japanese_ruby_context import display
from scriptneko.sdk import Unit
from hashlib import sha256
from dataclasses import replace
import re, json

FORMAT = 'vn_kirikiri:seven-days-ja-boundary-literals'
PACKAGE = 'vn_kirikiri:seven-days-ja-boundary-package'
SUFFIX = '-ja-boundary-'
SHAPES = {'a418debf4ab3b53dd3063e587b0a241af8f61dfdb03ce359b00a2a20052d07a8': [(8502, 8504, 'ruby', '84f7ebae6c5798f4405a82eca6f4bf398e7267f9d1334f92266a9cec7dea2b9c')], '517307b0f20854d842eb1805f5b8ebcbb62f2bd46600fed22ea8e8286f02d22f': [(20112, 20115, 'conditional', 'ac89b28f1ea20cdc451c9b4e7269778e2feb1b27e668a50f40488d74c745bb71'), (20124, 20127, 'conditional', 'b1aa7ad9aa474bf87d852b8c0763d88e0912bfa7bc810fd143aa1175e2526b29')], 'c58c94ff234051508425228e5e221fad24586dad1f76f5e56c79cf95d7b4c086': [(230, 233, 'prejump', '117e63359271b4d79f4cddf4f539fcfda87fd6429859693d330418851290e469')], '8de35367a89bc36dea3127be911a73639c0d6dbbc4c7cb2659ccf633336a8e27': [(50, 53, 'conditional', 'd4dea2e6f437b5f9406d688098aaa2dac9be82a6d8cd5b01e4f88eb62348d2d7'), (422, 425, 'conditional', 'a7aba8b6b1de7f3eb78bf38f3ad8d0cd91a50d1ad7de29c266f03c064d50b627')]}
JUMP = re.compile(r'([^\[\]]{1,8192})(\[jump target=[^\[\]\r\n]{1,140}\]\])')
CONTROL = {'if','else','endif','r','c','emb'}


def signature(data):
    return sha256(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def segments(body, kind):
    if kind == 'ruby':
        result = display(body, ideographic_separators=True, exact_anchors=True)
        if not result or len(result[0]) != 2 or len(result[1]) != 1:
            invalid()
        return [(start, stop) for start, stop, _ in result[0]]
    if kind == 'prejump':
        match = JUMP.fullmatch(body)
        if not match:
            invalid()
        value = match[1]
        return [(len(value)-len(value.lstrip(SPACE)), len(value.rstrip(SPACE)))]
    if kind != 'conditional':
        invalid()
    pairs = []
    pos = 0
    for cmd in [*TOKEN.finditer(body), None]:
        stop = cmd.start() if cmd else len(body)
        piece = body[pos:stop]
        if piece.strip(SPACE):
            start = pos + len(piece) - len(piece.lstrip(SPACE))
            pairs.append((start, pos + len(piece.rstrip(SPACE))))
        if cmd:
            if cmd['name'] not in CONTROL:
                invalid()
            pos = cmd.end()
    return pairs


def collect(lines, index, kind, before):
    # The unmodified language wrapper, commands on both sides, the speaker
    # marker and any ruby anchor must match the reviewed stock fingerprint.
    if not 3 <= index < len(lines)-1 or lines[index+1].strip() != '[endif]':
        invalid()
    if lines[index-1].strip() != '[else]':
        invalid()
    prev = lines[before-1].strip()
    actor = SPEAKER.fullmatch(prev)
    if lines[before].strip() != CONDITION or index-before != (2 if kind == 'ruby' else 3):
        invalid()
    line = lines[index]
    body = line.rstrip('\r\n')
    data = [prev if actor else None, lines[before:index], lines[index+1]]
    offset = 0
    fields = []
    for n,(start,end) in enumerate(segments(body, kind)):
        value = body[start:end]
        if start < offset or not literal(value) or value != value.strip(SPACE):
            invalid()
        key = f'line-{index+1}{SUFFIX}{n}'
        fields.append((index, start, end, Unit(key, value, speaker=actor[1] if actor else None)))
        data.extend((line[offset:start], None))
        offset = end
    data.append(line[offset:])
    if not fields:
        invalid()
    return fields, signature(data)


class BoundaryJapanese(StaticJapanese):
    shapes = SHAPES
    format_id = FORMAT

    def validate_config(self, config):
        super().validate_config(config)
        if signature(config['scenario']) not in SHAPES:
            invalid()

    def parse(self, raw, config):
        self.validate_config(config)
        base = super().parse(raw, config)
        path = config['scenario']
        lines = unwrap(raw,path)[2:].decode('utf-16-le').splitlines(keepends=True)
        writable = set(available_guard_lines(lines))
        used = {int(u.key.split('-', 2)[1])-1 for u in base.units}
        extra = []
        for before, index, kind, pin in self.shapes[signature(path)]:
            if index in used or before not in writable:
                invalid()
            spans, fingerprint = collect(lines, index, kind, before)
            if fingerprint != pin:
                invalid()
            used.add(index)
            extra.extend(spans)
        units = base.units + tuple(replace(u, order=i+len(base.units)) for i,(*_,u) in enumerate(extra))
        if len(units)>MAX_UNITS or len(units)!=len({u.key for u in units}):
            invalid()
        old, spans = base.state
        combined = tuple(sorted((*spans,*extra), key=lambda s:s[:3]))
        return replace(base, format_id=FORMAT, units=units, state=(old,combined))


class BoundaryPackage(StaticPackage):
    codec_id = PACKAGE

    def scenario_codec(self, path):
        if signature(path) in SHAPES:
            return BoundaryJapanese()
        return super().scenario_codec(path)

