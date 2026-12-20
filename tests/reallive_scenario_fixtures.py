"""Portable RealLive bytecode generated from structural facts, no game payload."""

import struct

from plugins.reallive.scene_compression import compress


def integer(value):
    return b'$\xff' + struct.pack('<i', value)


def reference(bank, index):
    return b'$' + bytes([bank]) + b'[' + integer(index) + b']'


def literal(text):
    raw = text.encode('cp932') if isinstance(text, str) else text
    return b'"' + raw.replace(b'"', b'\\"') + b'"'


def command(kind, module, opcode, args=(), *, overload=0, argc=None):
    header = struct.pack('<BBBHHB', 0x23, kind, module, opcode,
                         len(args) if argc is None else argc, overload)
    return header + (b'(' + b''.join(args) + b')' if args else b'')


def jump(target):
    return command(0, 1, 0) + struct.pack('<I', target)


def selection(options):
    return (command(0, 2, 1, argc=len(options)) + b'{\n\x01\x00'
            + b''.join(literal(option) + b'\n\x02\x00' for option in options) + b'}')


def build_scene(code, *, variant='planetarian-trial-en', names=(),
                kidoku=(1000000,), entrypoints=None, outer_tail=b'', encrypted_tail=b''):
    """Wrap generated code in compiler10002/0x1D0, with optional Western metadata.

    Text passed to literal() is CP932; ASCII literals work for both variants.
    Polyphonica non-ASCII native text must be encoded with its explicit Western
    wire transform, not by changing this fixture's binary/header structure.
    """
    name_table = bytearray()
    for name in names:
        value = name.encode('cp932') if isinstance(name, str) else name
        name_table.extend(struct.pack('<I', len(value) + 1) + value + b'\0')
    meta = b''
    if variant == 'polyphonica-trial-en':
        meta = struct.pack('<II', 23, 5) + b'RLdev\0' + struct.pack('<I', 140) + b'\0' * 4 + b'\x02'
    table = b''.join(struct.pack('<I', value) for value in kidoku)
    offset = 464 + len(table) + len(name_table) + len(meta)
    packed = compress(code, encrypted_tail)
    header = bytearray(464)
    struct.pack_into('<11I', header, 0, 464, 10002, 464, len(kidoku), len(table),
                     464 + len(table), len(names), len(name_table), offset, len(code), len(packed))
    struct.pack_into('<II', header, 0x2c, 0, 3)
    for index, target in (entrypoints or {}).items():
        struct.pack_into('<I', header, 0x34 + index * 4, target)
    return bytes(header) + table + name_table + meta + packed + outer_tail
