"""Generated MES6C06 records; no source game script or interpreter payload."""

import struct


def native_text(text):
    result = []
    aliases = {' ': '\u3000', "'": '\u2032', '"': '\u2033', '-': '\u2010', '\n': '／'}
    for ch in text:
        result.append(aliases[ch] if ch in aliases else chr(ord(ch) + 0xfee0)
                      if 0x21 <= ord(ch) <= 0x7e else ch)
    return ''.join(result).encode('cp932')


def string_record(opcode, native):
    payload = bytes((value - 32) & 255 for value in native) if 0x4f <= opcode <= 0x52 else native
    assert b'\0' not in payload
    return bytes((opcode,)) + payload + b'\0'


def image(records, checkpoints=()):
    code = b'\x6c\x06'
    starts = []
    for record in records:
        starts.append(len(code))
        code += record
    return (struct.pack('<I', len(checkpoints)) + b''.join(struct.pack('<I', starts[n]) for n in checkpoints)
            + code)


class SceneBuilder:
    def __init__(self):
        self.records = []
        self.checkpoints = []

    def message(self, value, *, speaker=None):
        prefix = '《♂' + speaker + '》' if speaker is not None else ''
        native = prefix.encode('cp932') + native_text(value)
        self.checkpoints.append(len(self.records))
        self.records.append(string_record(0x51, native))

    def choice(self, value, resource='synthetic/button'):
        self.records.append(b'\x08\x01\0')
        self.records.append(string_record(0x44, resource.encode('ascii')))
        self.records.append(string_record(0x52, native_text(value)))

    def modal(self, value):
        self.records.append(string_record(0x43, b'/n@14' + native_text(value)))

    def build(self):
        return image(self.records + [b'\0\0\0'], self.checkpoints)


def build_scene():
    builder = SceneBuilder()
    builder.records.append(string_record(0x31, b'opening'))
    builder.message('Hello world.', speaker='Ａｓｔｅｒ')
    builder.message('Empty me.')
    builder.message('Protected\ncontrol.')
    # Native comparison+02 trailer and matching1E01 marker. It is generated
    # structure only; the test never evaluates a comparison or runs a VM.
    builder.records.append(struct.pack('<B4h', 0x61, 1, 2, 0, 0))
    builder.records.append(b'\x02\x01\0')
    builder.choice('Choose left')
    builder.records.append(b'\x1e\x01\x01')
    builder.modal('Synthetic modal text')
    builder.records.append(string_record(0x3a, b'opening'))
    return builder.build()
