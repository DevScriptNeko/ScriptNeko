# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded SC3 index/token facts, without encoding or execution.

Field facts: CommitteeOfZero/sc3tools2945fe1a65e9e69c9c39eabcf729fd3895c4998f,
MIT reference. No author implementation is copied, translated or bundled here.
"""
from dataclasses import dataclass
from hashlib import sha256
import struct

MAX_BYTES = 64 * 1024**2
MAX_SLOTS = 100000
MAX_TOKENS = 500000
MAX_REGION = 1024**2
MAX_EXPRESSION = 4096
SINGLE = frozenset({0x00, 0x01, 0x02, 0x03, 0x05, 0x08, 0x09, 0x0a, 0x0b,
                    0x0e, 0x0f, 0x18, 0x19, 0x1a, 0x1e, 0x1f})
PARAM16 = frozenset({0x0c, 0x11, 0x12, 0x13})
EXPRESSION = frozenset({0x04, 0x15})


class SC3Error(ValueError):
    def __init__(self, code, *, at=-1, slot=-1, opcode=None):
        self.code, self.at, self.slot, self.opcode = code, at, slot, opcode
        super().__init__(code)


def require(value, code, **where):
    if not value:
        raise SC3Error(code, **where)


@dataclass(frozen=True)
class PhysicalString:
    owner: int
    aliases: tuple
    start: int
    end: int


@dataclass(frozen=True)
class Index:
    member_bytes: int
    table_start: int
    table_end: int
    offsets: tuple
    strings: tuple


@dataclass(frozen=True)
class Token:
    kind: str
    start: int
    end: int
    opcode: int | None


@dataclass(frozen=True)
class Region:
    tokens: tuple
    used_bytes: int
    tail_bytes: int
    empty_eof: bool = False


@dataclass(frozen=True)
class Script:
    digest: str
    index: Index
    regions: tuple


def header(raw, member_bytes):
    require(type(raw) is bytes and len(raw) == 12, 'header_extent')
    require(type(member_bytes) is int and 12 <= member_bytes <= MAX_BYTES, 'member_budget')
    require(raw[:4] == b'SC3\0', 'not_sc3')
    start, end = struct.unpack_from('<II', raw, 4)
    require(12 <= start <= end <= member_bytes and start % 4 == 0 and (end - start) % 4 == 0, 'index_bounds')
    require((end - start) // 4 <= MAX_SLOTS, 'index_slot_budget')
    return start, end


def index_from_parts(prefix, table, member_bytes, *, check=lambda: None):
    start, end = header(prefix, member_bytes)
    require(type(table) is bytes and len(table) == end - start, 'exact_table_extent')
    offsets = tuple(value[0] for value in struct.iter_unpack('<I', table))
    aliases = {}
    for slot, offset in enumerate(offsets):
        check()
        require(end <= offset <= member_bytes, 'string_offset_bounds', at=offset, slot=slot)
        aliases.setdefault(offset, []).append(slot)
    physical, points = [], sorted(aliases)
    for number, offset in enumerate(points):
        stop = points[number + 1] if number + 1 < len(points) else member_bytes
        group = tuple(aliases[offset])
        physical.append(PhysicalString(min(group), group, offset, stop))
    return Index(member_bytes, start, end, offsets, tuple(physical))


def _expression_end(raw, position, *, check, base, slot):
    start = position
    while True:
        check()
        require(position < len(raw), 'truncated_expression', at=base + position, slot=slot)
        require(position - start < MAX_EXPRESSION, 'expression_budget', at=base + start, slot=slot)
        tag = raw[position]
        if tag == 0:
            return position + 1
        # The selected author grammar gives expression token extents; it does
        # not require evaluating the operator, constant or trailing selector.
        width = (((tag & 0xe0) - 0x80) // 0x20 + 1) + 1 if tag >= 0x80 else 2
        require(position + width - start < MAX_EXPRESSION, 'expression_budget', at=base + start, slot=slot)
        require(position + width <= len(raw), 'truncated_expression_token', at=base + position, slot=slot)
        position += width


def lex_region(raw, *, base=0, slot=-1, empty_eof=False, check=lambda: None):
    require(type(raw) is bytes and len(raw) <= MAX_REGION, 'string_region_budget', at=base, slot=slot)
    if not raw:
        require(empty_eof, 'empty_unterminated_region', at=base, slot=slot)
        return Region((), 0, 0, True)
    tokens, position = [], 0
    while position < len(raw):
        check()
        require(len(tokens) < MAX_TOKENS, 'token_budget', at=base + position, slot=slot)
        start, op = position, raw[position]
        if op == 0xff:
            tokens.append(Token('terminator', base + start, base + start + 1, op))
            return Region(tuple(tokens), start + 1, len(raw) - start - 1)
        if op >= 0x80:
            while position < len(raw) and 0x80 <= raw[position] < 0xff:
                if (position - start) % 8192 == 0:
                    check()
                require(position + 2 <= len(raw), 'truncated_character_code', at=base + position, slot=slot)
                position += 2
            tokens.append(Token('text', base + start, base + position, None))
            continue
        if op in SINGLE:
            position += 1
            kind = 'control'
        elif op in PARAM16:
            require(position + 3 <= len(raw), 'truncated_parameter', at=base + position, slot=slot, opcode=op)
            position += 3
            kind = 'parameter'
        elif op in EXPRESSION:
            position = _expression_end(raw, position + 1, check=check, base=base, slot=slot)
            kind = 'expression'
        else:
            raise SC3Error('unsupported_control', at=base + position, slot=slot, opcode=op)
        tokens.append(Token(kind, base + start, base + position, op))
    raise SC3Error('missing_terminator', at=base + len(raw), slot=slot)


def scan(raw, *, check=lambda: None):
    require(type(raw) is bytes and 12 <= len(raw) <= MAX_BYTES, 'immutable_member_required')
    start, end = header(raw[:12], len(raw))
    index = index_from_parts(raw[:12], raw[start:end], len(raw), check=check)
    regions, token_count = [], 0
    for physical in index.strings:
        check()
        region = lex_region(raw[physical.start:physical.end], base=physical.start,
            slot=physical.owner, empty_eof=physical.start == len(raw), check=check)
        token_count += len(region.tokens)
        require(token_count <= MAX_TOKENS, 'aggregate_token_budget')
        regions.append(region)
    return Script(sha256(raw).hexdigest(), index, tuple(regions))


def control_signature(raw, region):
    """Exact retained native controls/expressions; no execution or text decode."""
    return tuple((token.kind, raw[token.start:token.end]) for token in region.tokens if token.kind != 'text')


def append_strings(raw, script, replacements, *, check=lambda: None):
    """Append changed terminated strings; only alias index words change in old bytes."""
    require(type(raw) is bytes and sha256(raw).hexdigest() == script.digest, 'source_snapshot_changed')
    owners = {p.owner: p for p in script.index.strings}
    require(type(replacements) is dict and not set(replacements) - set(owners), 'replacement_owners')
    output = bytearray(raw)
    for owner in sorted(replacements):
        check()
        physical, replacement = owners[owner], replacements[owner]
        require(type(replacement) is bytes and len(replacement) <= MAX_REGION, 'replacement_region_budget', slot=owner)
        original = lex_region(raw[physical.start:physical.end], base=physical.start, slot=owner,
            empty_eof=physical.start == len(raw), check=check)
        if original.empty_eof:
            require(replacement == b'', 'empty_eof_alias_not_editable', slot=owner)
            continue
        fresh = lex_region(replacement, base=0, slot=owner, check=check)
        require(fresh.tail_bytes == 0, 'replacement_trailing_bytes', slot=owner)
        require(control_signature(raw, original) == control_signature(replacement, fresh), 'replacement_control_changed', slot=owner)
        if replacement == raw[physical.start:physical.start + original.used_bytes]:
            continue
        require(len(output) + len(replacement) <= MAX_BYTES, 'rebuilt_member_budget')
        offset = len(output)
        output.extend(replacement)
        for slot in physical.aliases:
            struct.pack_into('<I', output, script.index.table_start + 4 * slot, offset)
    if len(output) != len(raw):
        # An unchanged zero-length EOF alias must stay empty. The first append
        # occupies the old EOF; leaving that pointer would invent new text for
        # an unrelated native slot. Move only these empty alias index words.
        for physical in script.index.strings:
            if physical.start == len(raw):
                for slot in physical.aliases:
                    struct.pack_into('<I', output, script.index.table_start + 4 * slot, len(output))
    return bytes(output)
