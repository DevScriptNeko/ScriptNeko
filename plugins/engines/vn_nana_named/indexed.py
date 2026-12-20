# SPDX-License-Identifier: GPL-3.0-only
"""Indexed Silky English MES. All offsets are relative to the instruction body."""
from bisect import bisect_right
from collections.abc import Mapping
from hashlib import sha256
import re
import struct

from plugins.vn_silky_nana import plugin as base
from scriptneko.sdk import Document, Unit

MES = {'variant': 'nanairo-indexed-en-v2'}
BRANCH = (0x14, 0x15, 0x16, 0x1B)
NUMERIC = BRANCH + (0x19, 0x1A, 0x32)
TEXT = re.compile(rb'[\x20-\x24\x26-\x3f\x41-\x7e]+')
CONTROL = re.compile(rb'%|\x81@')
check = base.english


def instructions(raw, start):
    pos = start
    while pos < len(raw):
        at = pos
        op = raw[pos]
        pos += 1
        if op in NUMERIC:
            pos += 4
        elif op in (0x0B, 0x33):
            end = raw.find(b'\0', pos, pos+65536)
            check(end >= pos)
            pos = end + 1
        elif op == 0x1C:
            check(pos < len(raw) and raw[pos] == 0)
            pos += 1
        else:
            check(op in (0, 1, 2, 3, 4, 5, 6, 12, 13, 14, 15, 17, 23, 24,
                         52, 53, 54, 58, 59, 60, 61, 62, 63, 65, 66, 67) or op >= 250)
        check(pos <= len(raw))
        yield at, op, pos


def speaker_of(prefix):
    from .plugin import ANCHOR, LABEL, CALL_DIGEST
    if not prefix.startswith((b'\x33vo\0', b'\x33name\0')):
        check(ANCHOR not in prefix)
        return None
    check(prefix.count(ANCHOR) == 1)
    args = prefix.partition(ANCHOR)[2]
    name = args.partition(b'\0')[0]
    check(LABEL.fullmatch(name) and sha256(args[len(name):len(name)+42]).hexdigest() == CALL_DIGEST)
    return name.decode('ascii') if name != b'???' else None


class IndexedScenario:
    api_version = 1
    format_id = 'vn_nana_named:indexed-en'
    version = '1.0.0'

    def validate_config(self, config):
        check(isinstance(config, Mapping) and dict(config) == MES)

    def parse(self, raw, config):
        self.validate_config(config)
        check(type(raw) is bytes and 8 <= len(raw) <= base.LIMIT)
        count, choices = struct.unpack_from('<II', raw)
        start = 8+4*(count+choices)
        check(count <= 10000 and choices <= 10000 and start <= len(raw))
        pointers = struct.unpack_from(f'<{count+choices}I', raw, 8)
        starts = bytearray(len(raw))
        jumps, units, fields = [], [], []
        previous = None
        msg = -1
        choice = 0
        for at, op, stop in instructions(raw, start):
            starts[at] = 1
            if op in BRANCH:
                check(len(jumps) < 100000)
                jumps.append((at+1, start+int.from_bytes(raw[at+1:stop], 'big')))
            elif op == 0x19:
                msg += 1
                check(msg < count and pointers[msg] == at-start
                      and int.from_bytes(raw[at+1:stop], 'big') == msg)
                line = stop
                literal = 0
                speaker = None
            elif op == 0x1A:
                check(choice < choices and pointers[count+choice] == stop-start
                      and int.from_bytes(raw[at+1:stop], 'big') == choice
                      and raw[stop:stop+1] == b'\x19')
                choice += 1
            elif op == 0x0B:
                check(msg >= 0 and stop-at <= 2050)
                if literal == 0:
                    speaker = speaker_of(raw[line:at])
                value = raw[at+1:stop-1]
                plain = CONTROL.sub(b'', value)
                check(plain.strip() and TEXT.fullmatch(plain))
                # Keep native formatting delimiters and full-width spaces out
                # of the editable text. No address ever points inside a field.
                for part, hit in enumerate(TEXT.finditer(value)):
                    if not hit[0].strip():
                        continue
                    key = f'message-{msg:05d}-{literal:02d}-{part:02d}'
                    name = speaker if literal == 0 or previous == 0x1C else None
                    check(len(units) < 50000)
                    units.append(Unit(key, hit[0].decode('ascii'), speaker=name, order=len(units)))
                    fields.append((at+1+hit.start(), at+1+hit.end()))
                literal += 1
            previous = op
        check(msg+1 == count and choice == choices)
        check(all(start <= target < len(raw) and starts[target] for _, target in jumps))
        return Document(self.format_id, raw, tuple(units), (tuple(fields), tuple(jumps)))

    def render(self, document, translations, config):
        check(type(document) is Document and isinstance(translations, Mapping))
        original = self.parse(document.raw, config)
        check(original == document and set(translations) <= {u.key for u in original.units})
        raw = original.raw
        fields, jumps = original.state
        parts = bytearray()
        ends, changes = [], [0]
        cursor = 0
        for unit, (left, right) in zip(original.units, fields, strict=True):
            new = translations.get(unit.key, unit.source)
            if new == unit.source:
                continue
            check(type(new) is str and 0 < len(new) <= 2048 and new.strip() and new.isascii()
                  and new.isprintable() and not set(new).intersection('%@\\[]<>'))
            check(len(parts)+left-cursor+len(new) <= base.LIMIT)
            parts.extend(raw[cursor:left])
            parts.extend(new.encode('ascii'))
            cursor = right
            ends.append(right)
            changes.append(len(parts)-cursor)
        if not ends:
            return raw
        check(len(parts)+len(raw)-cursor <= base.LIMIT)
        parts.extend(raw[cursor:])

        def shift(addr):
            return addr+changes[bisect_right(ends, addr)]

        count, choices = struct.unpack_from('<II', raw)
        start = 8+4*(count+choices)
        for pos in range(8, start, 4):
            addr = struct.unpack_from('<I', raw, pos)[0]+start
            struct.pack_into('<I', parts, pos, shift(addr)-start)
        for pos, target in jumps:
            struct.pack_into('>I', parts, shift(pos), shift(target)-start)
        result = bytes(parts)
        again = self.parse(result, config)
        check(again.state[1] == tuple((shift(p), shift(t)) for p, t in jumps))
        check([(u.key, u.source, u.speaker) for u in again.units] ==
              [(u.key, translations.get(u.key, u.source), u.speaker) for u in original.units])
        return result
