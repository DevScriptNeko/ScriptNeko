# SPDX-License-Identifier: GPL-3.0-only
"""Bounded GameMaker bytecode 17 string use analysis for Birth ME Code."""

from collections import defaultdict
import re
from struct import Struct, unpack_from

from scriptneko.sdk import GameAssetError

U32 = Struct('<I')
FUNCTION = Struct('<III')
ENTRY = Struct('<IIHHiI')
WORD = Struct('<HBB')
MAX_STRINGS = 20000
CONTROL = re.compile(r'\[[^\[\]\r\n]{0,128}\]|[\[\]]|\{[^{}\r\n]{0,128}\}|[{}]|\\[A-Za-z]')
MAX_CODE = 6 * 1024**2
SCENE = re.compile(r'gml_Object_obj_vn_[0-9]+_Step_0\Z')
PUSH = (0xc0, 0xc1, 0xc2, 0xc3, 0x84)
JUMP = (0xb6, 0xb7, 0xb8, 0xba, 0xbb)
CALL = 0xd9
STRING = (0xc0, 6)
INTEGER = (0x84, 15)
FIXED = frozenset(range(7, 22)) | frozenset((0x45, 0x86, 0x99, 0x9c, 0x9d, 0x9e, 0xff, *JUMP))
FORMS = {('vngen_text_create', 12), ('vngen_text_replace', 7)}


def fail(code, message):
    raise GameAssetError(code, message)


def value(raw, pos):
    if not 0 <= pos <= len(raw) - 4:
        fail('layout', 'Birth ME Code integer position is outside its native chunk')
    return U32.unpack_from(raw, pos)[0]


def strg(raw, base):
    count = value(raw, 0)
    first = (count + 1) * 4
    if not 1 <= count <= MAX_STRINGS or first >= len(raw):
        fail('limit', 'Birth ME Code string table exceeds its bounds')
    starts = tuple(value(raw, 4 + n * 4) - base for n in range(count))
    if starts[0] != first:
        fail('layout', 'Birth ME Code string directory does not begin after its pointers')
    result = []
    for start, end in zip(starts, starts[1:] + (len(raw),), strict=True):
        length = value(raw, start)
        if start + 5 + length > end or end > len(raw) or raw[start + 4 + length] != 0:
            fail('layout', 'Birth ME Code string is not contained in its original slot')
        data = raw[start + 4:start + 4 + length]
        if b'\0' in data:
            fail('layout', 'Birth ME Code string contains an embedded terminator')
        try:
            result.append((start, end, data.decode('utf-8', errors='strict')))
        except UnicodeError as error:
            raise GameAssetError('encoding', 'Birth ME Code strings must be strict UTF-8') from error
    return tuple(result)


def scene_layout(raw, base, names, string_count, checkpoint):
    size = len(raw)
    count = value(raw, 0)
    end = 4 + count * 4
    if not 1 <= count <= 4096 or not end < size <= MAX_CODE:
        fail('limit', 'Birth ME Code CODE table exceeds its native bounds')
    starts = [value(raw, 4 + i * 4) - base for i in range(count)]
    if (starts != sorted(set(starts)) or starts[0] < end
            or starts[-1] + ENTRY.size > size):
        fail('layout', 'Birth ME Code CODE records are not uniquely ordered')
    instructions, layouts = {}, {}
    for record in starts:
        checkpoint()
        name, length, _, _, relative, _ = ENTRY.unpack_from(raw, record)
        code = record + 12 + relative
        if name not in names or not end <= code <= code + length <= starts[0] or length % 4:
            fail('layout', 'Birth ME Code script record references an invalid native extent')
        layout = layouts.get((code, length))
        if layout is None:
            rows = []
            p = code
            while p < code + length:
                extra = 0
                argument, kind, opcode = WORD.unpack_from(raw, p)
                if opcode in PUSH:
                    if kind not in (0, 2, 3, 5, 6, 15):
                        fail('variant', 'Birth ME Code push uses an unsupported operand type')
                    extra = {0: 8, 2: 4, 3: 8, 5: 4, 6: 4, 15: 0}[kind]
                elif opcode == CALL or (opcode == 0x45 and kind & 15 != 15) or (opcode == 0xff and kind == 2):
                    extra = 4
                elif opcode not in FIXED:
                    fail('variant', 'Birth ME Code opcode is outside the qualified bytecode map')
                if p + 4 + extra > code + length:
                    fail('layout', 'Birth ME Code instruction ends beyond its script')
                operand = value(raw, p + 4) if extra else argument
                if (opcode, kind) == STRING and operand >= string_count:
                    fail('layout', 'Birth ME Code string operand exceeds its table')
                if opcode in JUMP:
                    operand = value(raw, p) & 0xffffff
                row = (p + base, opcode, kind, operand, argument)
                rows.append(row)
                instructions[p + base] = row
                p += 4 + extra
            layout = tuple(rows)
            layouts[code, length] = layout
        yield names[name], layout, instructions


def function_calls(raw, code, base, names, instructions):
    count = value(raw, 0)
    if not 1 <= count <= 4096 or 4 + FUNCTION.size * count > len(raw):
        fail('layout', 'Birth ME Code function table exceeds its native bounds')
    calls = {}
    for n in range(count):
        name, occurrences, current = FUNCTION.unpack_from(raw, 4 + n * FUNCTION.size)
        if name not in names or occurrences > len(instructions):
            fail('layout', 'Birth ME Code function record exceeds its native bounds')
        if occurrences == 0:
            if current != 0xffffffff:
                fail('layout', 'Birth ME Code empty function chain lacks its sentinel')
            continue
        for step in range(occurrences):
            row = instructions.get(current)
            if row is None or row[1] != CALL or current in calls:
                fail('layout', 'Birth ME Code function chain does not point to a unique call')
            calls[current] = names[name]
            delta = value(code, current - base + 4) & 0x07ffffff
            if step + 1 < occurrences and not delta:
                fail('layout', 'Birth ME Code function chain contains a zero step')
            current += delta
    if any(row[1] == CALL and p not in calls for p, row in instructions.items()):
        fail('layout', 'Birth ME Code contains an unindexed native function call')
    return calls


def branch_targets(rows):
    targets = set()
    for address, opcode, _, wire, _ in rows:
        if opcode in JUMP and wire != 0xf00000:
            displacement = (wire & 0x3fffff) - (wire & 0x400000)
            targets.add(address + displacement * 4)
    return targets


def speaker_name(raw):
    name = raw.strip() if raw else ''
    return name if name and name != '???' and len(name) <= 128 and name.isprintable() else None


def qualified(str_raw, str_base, code, code_base, functions, checkpoint, *, extra_scene=None):
    strings = strg(str_raw, str_base)
    names = {start + str_base + 4: text for start, _, text in strings}
    scenes = list(scene_layout(code, code_base, names, len(strings), checkpoint))
    calls = function_calls(functions, code, code_base, names, scenes[-1][2])
    users, candidates = defaultdict(set), defaultdict(dict)
    for name, rows, _ in scenes:
        checkpoint()
        targets = branch_targets(rows)
        scene = SCENE.fullmatch(name) or name == extra_scene
        for i, (at, op, kind, operand, arguments) in enumerate(rows):
            if (op, kind) == STRING:
                users[operand].add(at)
            if not scene or (calls.get(at), arguments) not in FORMS or i < 6:
                continue
            body, b_conv, speaker, s_conv, entity, e_conv = rows[i - 6:i]
            if (any(row[0] in targets for row in (b_conv, speaker, s_conv, entity, e_conv, rows[i]))
                    or body[1:3] != STRING or speaker[1:3] not in (STRING, INTEGER)
                    or entity[1:3] not in (STRING, INTEGER)):
                continue
            pairs = ((body, b_conv), (speaker, s_conv), (entity, e_conv))
            if any(cv[1:3] != (0x07, 0x56 if term[1:3] == STRING else 0x52) for term, cv in pairs):
                continue
            text_id = body[3]
            text = strings[text_id][2]
            if not any(ch.isalpha() for ch in CONTROL.sub('', text)):
                continue
            label = strings[speaker[3]][2] if speaker[1:3] == STRING else None
            candidates[text_id][body[0]] = speaker_name(label)
    result = []
    for text_id, refs in sorted(candidates.items()):
        if refs.keys() != users[text_id]:
            continue
        roles = set(refs.values())
        start, end, _ = strings[text_id]
        result.append((text_id, end - start - 5, next(iter(roles)) if len(roles) == 1 else None))
    if not result:
        fail('layout', 'Birth ME Code has no exclusively qualified VNgen text operands')
    return tuple(result)
