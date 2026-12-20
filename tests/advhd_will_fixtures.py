"""Generated inert old-Will scripts. No upstream/game bytecode or dialogue."""

import struct


def stringz(value):
    return value.encode('cp932') + b'\0'


def text(value, *, name=None, text_id=1):
    if name is None:
        return b'\x41' + struct.pack('<H', text_id) + b'\0' + stringz(value)
    return b'\x42' + struct.pack('<H', text_id) + b'\0\0' + stringz(name) + stringz(value)


class ScriptBuilder:
    def __init__(self):
        self.code = bytearray()
        self.labels = {}
        self.pointers = []

    def label(self, name):
        self.labels[name] = len(self.code)

    def add(self, value):
        self.code.extend(value)

    def jump(self, name, *, relative=False):
        if relative:
            self.code.extend(b'\x01\x03\x00\x00\x00\x00')
            at = len(self.code)
            self.code.extend(b'\0' * 5)
            self.pointers.append((at, name, len(self.code)))
        else:
            self.code.append(6)
            at = len(self.code)
            self.code.extend(b'\0' * 5)
            self.pointers.append((at, name, None))

    def choices(self, entries):
        """Entries (display, destination, local_bool) use typed 06/07 branches."""
        self.code.extend(b'\x02' + struct.pack('<H', len(entries)))
        for index, (display, destination, local) in enumerate(entries):
            self.code.extend(struct.pack('<H', index) + stringz(display))
            self.code.extend(b'\x01' + struct.pack('<H', 20 + index))
            if local:
                self.jump(destination)
            else:
                self.code.extend(b'\x07' + stringz(destination))

    def build(self, *, tail=b''):
        result = bytearray(self.code)
        for at, name, base in self.pointers:
            target = self.labels[name]
            struct.pack_into('<i' if base is not None else '<I', result, at,
                             target - base if base is not None else target)
        return bytes(result) + tail


def build_scene(variant='ymk-trial-en'):
    builder = ScriptBuilder()
    builder.label('start')
    builder.jump('finish', relative=True)
    builder.add(text('Hello world.', name='Aster', text_id=10))
    builder.add(text('Empty me.', text_id=11))
    # A resource string that must never become a text unit.
    builder.add(b'\x50' + stringz('synthetic_table'))
    builder.add(b'\x82' + (b'\x02\0\0' if variant == 'ymk-trial-en' else b'\0'))
    if variant == 'ymk-trial-en':
        builder.choices((('Choose left.', 'finish', True),
                         ('Choose right.', 'synthetic_scene', False)))
    builder.jump('start')
    builder.label('finish')
    builder.add(b'\xff')
    return builder.build(tail=b'inert source tail\0\x06\xff')
