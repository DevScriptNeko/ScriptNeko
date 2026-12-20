"""Synthetic AliceSoft native wire images; no proprietary game assets."""
import struct
import zlib
from hashlib import sha256
from io import BytesIO

from PIL import Image

from plugins.alicesoft.archive import BitWriter, Random


def words(*values):
    return struct.pack('<' + 'i' * len(values), *values)


def msg_table(messages):
    output = [b'MSG1', words(len(messages), 0)]
    for text in messages:
        raw = text.encode('cp932')
        output.extend((words(len(raw)), bytes((v + i + 0x60) & 255 for i, v in enumerate(raw))))
    return b''.join(output)


def ain(messages=('Synthetic dialogue.', '', 'Another line.'), *, code=None):
    if code is None:
        code = words(0)[:0] + struct.pack('<HiHiHi', 97, 0, 89, 0, 126, 0)
    typ = words(0, -1, 0)
    function = words(0) + b'main\0' + typ + words(0, 0, 0, 0)
    plain = (b'VERS' + words(14) + b'CODE' + words(len(code)) + code
             + b'FUNC' + words(1) + function + b'GLOB' + words(0)
             + b'STRT' + words(0) + msg_table(messages) + b'MAIN' + words(0)
             + b'HLL0' + words(0) + b'SWI0' + words(0) + b'GVER' + words(1)
             + b'STR0' + words(2) + b'protected/path.qnt\0native_control\0'
             + b'DELG' + words(0, 0) + b'OBJG' + words(0) + b'ENUM' + words(0))
    packed = zlib.compress(plain)
    return b'AI2\0\0\0\0\0' + words(len(plain), len(packed)) + packed


def _vector(bits, values, width):
    bits.word(len(values))
    random = Random(len(values))
    for value in values:
        bits.put(0, (random.get() & 3) + 1)
        random.get()
        bits.put(value & 255, 8)
        if width == 16:
            bits.put(value >> 8, 8)


def afa(members=(('first.qnt', b'native-first'), ('folder/second.bin', b'opaque-second'))):
    plain = BitWriter()
    plain.put(0, 1)
    plain.word(len(members))
    payload, offset = [], 0
    for name, data in members:
        plain.put(0, 2)
        _vector(plain, list(name.encode('cp932')), 16)
        plain.word(0x12345678)
        plain.word(0x87654321)
        plain.word(offset)
        plain.word(len(data))
        offset += len(data)
        payload.append(data)
    packed = zlib.compress(bytes(plain.data))
    index = BitWriter()
    index.put(0, 1)
    _vector(index, [v ^ 0xa4 for v in range(256)], 8)
    index.word(len(packed))
    index.word(len(plain.data))
    for byte in packed:
        index.put(byte, 8)
    return b'AFAH' + words(len(index.data) + 4, 3) + bytes(index.data) + b''.join(payload)


def qnt(width=3, height=3, alpha=True):
    # Independent straightforward predictor/plane encoder with deliberately
    # nonzero padding, exercising odd native dimensions and hidden RGB.
    rgba = bytes((x * 19 + y * 41 + c * 57) & 255 for y in range(height) for x in range(width) for c in range(4))
    evenw, evenh = (width + 1) & ~1, (height + 1) & ~1
    residual = bytearray(len(rgba))
    for y in range(height):
        for x in range(width):
            for c in range(4):
                at = (y * width + x) * 4 + c
                if not y and not x:
                    residual[at] = rgba[at]
                    continue
                if not y:
                    predicted = rgba[at - 4]
                elif not x:
                    predicted = rgba[at - width * 4]
                else:
                    predicted = (rgba[at - width * 4] + rgba[at - 4]) // 2
                residual[at] = (predicted - rgba[at]) & 255
    color = bytearray()
    for c in (2, 1, 0):
        for y in range(0, evenh, 2):
            for x in range(evenw):
                for dy in (0, 1):
                    color.append(residual[((y + dy) * width + x) * 4 + c] if y + dy < height and x < width else 71)
    alphabytes = bytearray()
    for y in range(evenh):
        for x in range(evenw):
            alphabytes.append(residual[(y * width + x) * 4 + 3] if y < height and x < width else 63)
    colors = zlib.compress(bytes(color))
    alphas = zlib.compress(bytes(alphabytes)) if alpha else b''
    header = b'QNT\0' + words(2, 68, -3, 5, width, height, 24, 1, len(colors), len(alphas)) + b'header-padding-preserved!'.ljust(24, b'!')[:24]
    assert len(header) == 68
    if not alpha:
        rgba = bytes(255 if i % 4 == 3 else value for i, value in enumerate(rgba))
    return header + colors + alphas, rgba


def ajp(width=3, height=3):
    image = Image.new('RGB', (width, height), (0, 0, 0))
    stream = BytesIO()
    image.save(stream, format='JPEG', quality=100, subsampling=0)
    jpeg = stream.getvalue()
    alpha = bytes((i * 19) & 255 for i in range(width * height))
    packed = zlib.compress(alpha)
    key = bytes.fromhex('5d91ae874a5641cd83ec4c92b5cb1634')
    def crypt(data):
        result = bytearray(data)
        for i in range(min(16, len(result))):
            result[i] ^= key[i]
        return bytes(result)
    header = b'AJP\0' + words(1, 60, width, height, 60, len(jpeg), 60 + len(jpeg), len(packed), len(alpha)) + b'preserved-AJP-header!'[:20]
    assert len(header) == 60
    return header + crypt(jpeg) + crypt(packed)


def flat(*, atlas=False):
    libraries = []
    for name, kind, payload in [('protected-timeline', 5, b'opaque timeline\0'), ('image', 2, words(1) + ajp())]:
        encoded = bytes(byte ^ 0x55 for byte in name.encode())
        entry = words(len(encoded)) + encoded
        entry += b'\0' * ((-len(entry)) & 3)
        entry += words(kind, len(payload)) + payload
        entry += b'\0' * ((-len(entry)) & 3)
        libraries.append(entry)
    flatheader = words(15, 30, 1280, 720) + b'protected native animation header'.ljust(48, b'\0')
    def section(tag, body):
        return tag + words(len(body)) + body
    result = (section(b'ELNA', b'') + section(b'FLAT', flatheader) + section(b'MTLC', b'opaque native timelines'.ljust(24, b'\0'))
              + section(b'LIBL', words(2) + b''.join(libraries)))
    if atlas:
        image = ajp(4, 5)
        metadata = words(1, 5) + b'opaque'[:5] + b'\0' * 3 + words(1, 2, 3, 4)
        table = words(1, len(image)) + image + b'\0' * ((-len(image)) & 3) + metadata
        result += section(b'TALT', table)
    return result


def dcf(width=32, height=32):
    raw, rgba = qnt(width, height)
    name = b'base.png'
    shift = len(name) % 7 + 1
    encoded = bytes(((x >> shift) | (x << (8 - shift))) & 255 for x in name)
    header = b'dcf ' + words(20 + len(name), 1, width, height, 32, len(name)) + encoded
    count = (width // 16) * (height // 16)
    mask = words(count) + bytes([1] + [0] * (count - 1))
    packed = words(len(mask)) + zlib.compress(mask)
    return header + b'dfdl' + words(len(packed)) + packed + b'dcgd' + words(len(raw)) + raw


def ex_string(value):
    raw = value.encode('cp932')
    raw += b'\0' * ((-len(raw)) & 3)
    return words(len(raw)) + raw


def ex():
    columns = [('名前', True), ('表示名', False), ('ＣＧ名', False), ('説明', False)]
    fields = words(len(columns)) + b''.join(words(3) + ex_string(name) + words(0, int(indexed)) for name, indexed in columns)
    values = ['protected-item-id', 'Synthetic item title', 'protected/resource.qnt', 'Description: %d items.']
    table = fields + words(1, len(columns)) + b''.join(words(3) + ex_string(value) for value in values)
    first = ex_string('アイテム情報') + table
    # A native tree leaf contains a sized list with one protected integer
    # and one displayed hint string; all ancestor lengths must be rebuilt.
    text = ex_string('Synthetic hint text.')
    listing = words(2, 1, 4, 73, 3, len(text)) + text
    leaf = ex_string('protected-hint-tree-key') + words(1, 5)
    value = ex_string('protected-hint-leaf-key') + listing
    leaf += words(len(value)) + value + words(0)
    second = ex_string('ヒント情報') + leaf
    plain = words(4, len(first)) + first + words(6, len(second)) + second
    # Independent enumeration of the byte permutation's inverse.
    inverse = bytearray(256)
    for value in range(256):
        count = bin(value).count('1')
        direction = count if count & 1 else -count
        shift = direction % 8
        transformed = ((value << shift) | (value >> ((8 - shift) % 8))) & 255
        inverse[transformed] = value
    packed = zlib.compress(plain).translate(bytes(inverse))
    return b'HEAD' + words(12) + b'EXTF' + words(1, 2) + b'DATA' + words(len(packed), len(plain)) + packed


def literal_ain():
    code = (struct.pack('<HiHiHiHiHiHi', 97, 0, 65, 0, 48, 1, 65, 0, 48, 2, 126, 0)
            + struct.pack('<HiHHi', 97, 1, 47, 126, 1)
            + struct.pack('<HiHHi', 97, 2, 47, 126, 2))
    def function(address, name, argument=None):
        value = words(address) + name.encode() + b'\0' + words(0, -1, 0)
        value += words(int(argument is not None), int(argument is not None), 0, 0)
        if argument is not None:
            value += argument.encode() + b'\0\0' + words(12, -1, 0, 0)
        return value
    functions = function(0, 'main') + function(36, 'SyntheticDisplay', 'text') + function(50, 'SyntheticResource', 'resource')
    plain = (b'VERS' + words(14) + b'CODE' + words(len(code)) + code
             + b'FUNC' + words(3) + functions + b'GLOB' + words(0) + b'STRT' + words(0)
             + msg_table(('Synthetic message.',)) + b'MAIN' + words(0)
             + b'HLL0' + words(0) + b'SWI0' + words(0) + b'GVER' + words(1)
             + b'STR0' + words(1) + b'Shared native alias\0'
             + b'DELG' + words(0, 0) + b'OBJG' + words(0) + b'ENUM' + words(0))
    packed = zlib.compress(plain)
    binding = {'function_id': 1, 'name': 'SyntheticDisplay', 'argument_kinds': [12],
               'display_arguments': [0], 'normalized_body_sha256': sha256(code[36:50]).hexdigest()}
    return b'AI2\0\0\0\0\0' + words(len(plain), len(packed)) + packed, binding
