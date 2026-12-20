"""Generated native PSS00 literals/services; no proprietary wrapper code."""

import struct


class SceneBuilder:
    def __init__(self):
        self.code = bytearray()
        self.pool = bytearray()
        self.functions = []
        self.labels = {}
        self.jumps = []

    def label(self, name):
        self.labels[name] = len(self.code)

    def expression(self, value, *, text=False):
        if text:
            native = value.encode('cp932') + b'\0'
            value = len(self.pool)
            self.pool.extend(native)
        self.code.extend(struct.pack('<HHIH', 0x201 if text else 0x200,
                                     0x120 if text else 0x100, value & 0xffffffff, 0x20f))
        self.code.extend(struct.pack('<H', 0x430))

    def prose(self, value):
        self.expression(value, text=True)
        self.expression(-1)
        self.expression(0)
        self.code.extend(struct.pack('<H', 0x2112))

    def subtitle(self, value):
        self.expression(value, text=True)
        self.code.extend(struct.pack('<H', 0x2179))

    def base_title(self):
        self.expression('Majipuri', text=True)
        self.code.extend(struct.pack('<H', 0x2178))

    def jump(self, label):
        self.code.extend(struct.pack('<HI', 0x400, 0))
        self.jumps.append((len(self.code) - 4, label))

    def build(self):
        code = bytearray(self.code)
        for at, label in self.jumps:
            struct.pack_into('<I', code, at, self.labels[label])
        table = b''.join(struct.pack('<I', offset) for offset in self.functions)
        payload = table + code + self.pool
        header = struct.pack('<12I', 0x30535350, 48, 0, 0, len(self.functions), len(code),
                             0, len(self.pool), 0, len(payload), len(payload), 0)
        return header + payload


def build_scene():
    builder = SceneBuilder()
    builder.base_title()
    builder.prose('Hello world.')
    builder.prose('Empty me.')
    builder.prose(r'Protected\ncontrol.')
    builder.jump('finish')
    # A subtitle is a typed native UI field, exercising the same public host
    # unit contract as a choice label. Actual complex choice wrappers are
    # certified against the full private corpus, never copied to fixtures.
    builder.subtitle('Synthetic UI label')
    builder.label('finish')
    builder.code.extend(struct.pack('<HH', 0x411, 0))
    return builder.build()
