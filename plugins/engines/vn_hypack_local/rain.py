# SPDX-License-Identifier: GPL-3.0-only
"""English SR10 print and choice records. Keep layout-only slots intact."""
from collections.abc import Mapping
from hashlib import sha256
import struct

from scriptneko.sdk import Document, Unit, FormatError
from .rain_roles import CODES, LABELS
from .scene import BRACKETS, MAX, refs, split

CFG = {'variant': 'symphonic-en-sr10'}


def require(ok, message):
    if not ok:
        raise FormatError('sr10', message)


def continues(gap):
    """Recognize only the observed explicit newline, voice, wait and in-line event sequences."""
    if gap == b'A\0':
        return True
    if len(gap) not in (8, 10, 16, 20, 28, 30):
        return False
    # A literal is one opcode followed by its little-endian uint32 operand.
    pos = 0
    ops = []
    while pos < len(gap):
        op = struct.unpack_from('<H', gap, pos)[0]
        pos += 6 if op == 1 else 2
        ops.append(op)
    return pos == len(gap) and tuple(ops) in (
        (65, 1, 75), (1, 72), (1, 72, 1, 84), (1, 1, 1, 101),
        (1, 72, 1, 1, 1, 101), (1, 72, 1, 1, 1, 101, 65),
    )


class Rain:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_hypack_local:rain'

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) == CFG, 'Select Symphonic Rain English')

    def parse(self, raw, config):
        self.validate_config(config)
        head, code, fields = split(raw, rain=True)
        marks = refs(code, len(fields), rain=True)
        labels = {i: match[1] for i, s in enumerate(fields) if (match := BRACKETS.fullmatch(s))}
        positions = b''.join(struct.pack('<H', i) for i in labels)
        pin = sha256(head[:4] + head[8:56] + head[60:] + positions).hexdigest()
        originals = bytes.fromhex(CODES[pin]) if pin in CODES else None
        require(originals is None or len(originals) == len(labels), 'Incorrect speaker count')
        identities = dict(labels) if originals is None else dict(zip(labels, (LABELS[n] for n in originals)))
        units = []
        owner = None
        for i, (value, (pos, choice)) in enumerate(zip(fields, marks)):
            if not i or choice or not continues(code[marks[i-1][0]+8:pos]):
                owner = None
            if not value.strip():
                require(not choice and value in ('', ' ', '\t'*4), 'Unexpected layout field')
                continue
            if i in labels:
                require(not choice and i+1 < len(fields) and not marks[i+1][1]
                        and continues(code[pos+8:marks[i+1][0]]) and code[pos:pos+10].endswith(b'A\0'),
                        'Unexpected speaker position')
                value = labels[i]
                require(value.strip(), 'Blank speaker')
                # A consecutive pair of labels introduces a simultaneous utterance.
                owner = (owner + ' & ' if i-1 in labels else '') + identities[i]
                kind, speaker = 'label', None
            else:
                require('[' not in value and ']' not in value, 'Invalid label syntax')
                kind, speaker = ('choice', None) if choice else ('line', owner)
            units.append(Unit(f'{kind}-{i+1:04d}', value, speaker=speaker, order=len(units)))
        return Document(self.format_id, raw, tuple(units), len(head))

    def render(self, document, translations, config):
        require(type(document) is Document and isinstance(translations, Mapping), 'Expected SR10 document')
        doc = self.parse(document.raw, config)
        require(doc == document and doc.state == document.state
                and set(translations) <= {u.key for u in doc.units}, 'Changed snapshot or unknown translation key')
        head = bytearray(doc.raw[:doc.state])
        body = bytearray()
        by_slot = {int(u.key.split('-')[1]): u for u in doc.units}
        cursor = doc.state
        for slot in range(1, struct.unpack_from('<I', head, 60)[0] + 1):
            n = struct.unpack_from('<H', doc.raw, cursor)[0]
            unit = by_slot.get(slot)
            if unit is None or unit.key not in translations:
                body.extend(doc.raw[cursor:cursor+n])
            else:
                value = translations[unit.key]
                require(type(value) is str and 0 < len(value) <= 8192 and value.strip()
                        and value.isprintable() and '[' not in value and ']' not in value,
                        'Keep label brackets and native control syntax intact')
                if unit.key.startswith('label-'):
                    value = '[' + value + ']'
                field = value.encode('utf8') + b'\0'
                field += bytes(len(field) % 2)
                body.extend(struct.pack('<H', len(field)+2) + field)
            cursor += n
            require(len(head) + len(body) <= MAX, 'SR10 size limit exceeded')
        struct.pack_into('<I', head, 56, len(body))
        body.extend(bytes(-len(body) % 16))
        struct.pack_into('<I', head, 4, len(head) + len(body))
        data = bytes(head + body)
        fresh = self.parse(data, config)
        require([(u.key, u.source) for u in fresh.units]
                == [(u.key, translations.get(u.key, u.source)) for u in doc.units], 'SR10 field order changed')
        return data
