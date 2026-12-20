# SPDX-License-Identifier: GPL-3.0-only
"""Finite hover text values for the exact compiled Birth flowchart."""
from hashlib import sha256
import json
from string import ascii_lowercase, ascii_uppercase

from .birth_keyboard_identity import identity


DIRECT = (176, 408, 1163, 1171, 1172)
COMPARED = (1163, 1171, 1173, 408, 176)
ROUTES = ((1165, False), (1166, True), (1168, False), (1169, True), (1170, False), (None, False))
MUTABLE = frozenset((1163, 1165, 1168, 1170, 1171, 1172))
OPERANDS = set(DIRECT) | set(COMPARED) | {field for field, _ in ROUTES if field is not None}
IMMUTABLE = tuple(sorted(OPERANDS - MUTABLE))
UPPER = str.maketrans(ascii_lowercase, ascii_uppercase)


def signature(values, slots):
    body = json.dumps([values[slot] for slot in slots], ensure_ascii=True, separators=(',', ':'))
    return sha256(body.encode('ascii')).hexdigest()


def truth(values, titles, canonical):
    outputs = [values[slot] for slot in DIRECT]
    for slot in titles:
        title = values[slot]
        upper = title.translate(UPPER)
        digits = ''.join(char for char in title if '0' <= char <= '9')
        for field, digits_only in ROUTES:
            value = digits if digits_only else upper
            if field is None:
                outputs.append(value)
            else:
                literal = values[field]
                # Preserve both concat orders, which also guards the conservative superset.
                outputs.extend((value + literal, literal + value))
    outcomes = tuple(map(canonical, outputs))
    return bytes(item == canonical(values[operand]) for operand in COMPARED for item in outcomes)


def matrix_signature(values, titles):
    raw = truth(values, titles, str)
    folded = truth(values, titles, identity)
    return len(raw), sha256(raw).hexdigest(), sha256(folded).hexdigest()
