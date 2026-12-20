# SPDX-License-Identifier: GPL-3.0-only
"""Fixed UTF-16 fields and palette-compatible icon pixels in exact Tokyo Babel stock."""
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
from struct import iter_unpack, pack, pack_into

from PIL import Image

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC, _check, _xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import GameAssetError, decode_png_rgba

from . import tokyo_pe_tabs


PROFILE = ('profile_tokyo_babel_localization:windows-steam-443380-native-windows-resources-v1', '1.6.0')
EXE = 'tokyobabel.exe'
STOCK = {'size': 482304, 'sha256': 'ee8a74d9b31a049ca4e4941db97ba60449ae6dd986428a0afbccfcf8cde3806a'}
CHECKSUM = 344
LABELS = {'101-title': (476334, 8), '102-control-1023': (477264, 12),
          '103-control-1042': (478152, 6), '104-control-1060': (479392, 14)}
ICONS = {'1-1041.png': (426864, 2216, 32, 8), '2-1041.png': (429080, 1384, 16, 8),
         '110-0.png': (472200, 3240, 32, 24), '111-0.png': (475440, 872, 16, 24)}


def require(test, message, code='invalid'):
    if not test:
        raise GameAssetError(code, message)


def matches(raw):
    return len(raw) == STOCK['size'] and sha256(raw).hexdigest() == STOCK['sha256']


def checksum(raw):
    view = memoryview(raw)
    total = sum(word for area in (view[:CHECKSUM], view[CHECKSUM+4:]) for (word,) in iter_unpack('<H', area))
    while total > 0xffff:
        total = (total & 0xffff) + (total >> 16)
    return total + len(raw)


def icon_read(raw, width, bits):
    blob = pack('<HHHBBBBHHII', 0, 1, 1, width, width, 0, 0, 1, bits, len(raw), 22) + bytes(raw)
    with Image.open(BytesIO(blob)) as image:
        require(image.size == (width, width), 'The Tokyo Babel icon extent changed')
        return image.convert('RGBA').tobytes()


def icon_render(old, width, bits, target):
    original = icon_read(old, width, bits)
    require(len(target) == len(original) and target[3::4] == original[3::4], 'The Tokyo Babel icon alpha mask must be preserved')
    start = 1064 if bits == 8 else 40
    stride = (width * bits + 31) // 32 * 4
    colors = {}
    if bits == 8:
        for index in range(256):
            colors.setdefault(old[40+index*4:43+index*4][::-1], index)
    result = bytearray(old)
    for pixel in range(width * width):
        at = 4 * pixel
        before, after = original[at:at+4], target[at:at+4]
        if before == after:
            continue
        require(after[3] == 255, 'Only opaque pixels of the Tokyo Babel icon can be edited')
        y, x = divmod(pixel, width)
        destination = start + (width - 1 - y) * stride + x * (bits // 8)
        rgb = after[:3]
        if bits == 8:
            require(rgb in colors, 'Indexed Tokyo Babel icons must keep their native palette')
            result[destination] = colors[rgb]
        else:
            result[destination:destination+3] = rgb[::-1]
    require(icon_read(result, width, bits) == target, 'The Tokyo Babel icon did not reopen to its authored pixels')
    return bytes(result)


def authored(stock, labels, pixels, *, tabs=None):
    require(matches(stock), 'Select the exact unsigned Tokyo Babel executable', 'source_fingerprint')
    require(type(labels) is dict and labels.keys() <= LABELS.keys() and pixels.keys() <= ICONS.keys(),
            'Use the known Tokyo Babel template and icon identities')
    output = bytearray(stock)
    for key, value in labels.items():
        offset, length = LABELS[key]
        try:
            valid = type(value) is str and value.strip() and value.isprintable()
            encoded = value.encode('utf-16-le', 'strict') if valid else b''
        except UnicodeError:
            encoded = b''
        require(len(encoded) == length, 'Tokyo Babel template labels must preserve their exact UTF-16 width')
        output[offset:offset+length] = encoded
    for key, value in pixels.items():
        offset, length, width, bits = ICONS[key]
        output[offset:offset+length] = icon_render(stock[offset:offset+length], width, bits, value)
    if tabs is not None:
        try:
            tokyo_pe_tabs.author(stock, output, tabs)
        except (UnicodeError, ValueError) as error:
            raise GameAssetError('invalid', 'Use only the exact Tokyo Babel CP932 configuration tabs') from error
    require(output != stock, 'There are no changes in the supplied Tokyo Babel templates, icons or tabs')
    pack_into('<I', output, CHECKSUM, checksum(output))
    return bytes(output)


def edit(stock, labels, pngs, *, tabs=None):
    require(pngs.keys() <= ICONS.keys(), 'Use the known Tokyo Babel icon identities')
    pixels = {}
    for key, source in pngs.items():
        width, height, rgba = decode_png_rgba(source)
        require(width == height == ICONS[key][2], 'The Tokyo Babel icon extent must be preserved')
        pixels[key] = rgba
    return authored(stock, labels, pixels, tabs=tabs)


def applies(profile, name, path):
    identity = (profile.get('profile_id'), profile.get('version'))
    if (identity != PROFILE and identity not in tokyo_pe_tabs.TAB_PROFILES) or EXE.casefold() not in (name.casefold(), path.casefold()):
        return False
    if name != EXE or path != EXE:
        raise PatchError('invalid_outputs')
    return True


def encode(original, target, output, *, name, original_size, output_size, checkpoint=None, progress=None, allow_tabs=False):
    size = STOCK['size']
    if name != EXE or (original_size, output_size) != (size, size):
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    old = original.read(size + 1)
    if not matches(old):
        raise PatchError('source_changed')
    _check(checkpoint)
    new = target.read(size + 1)
    if len(new) != size:
        raise PatchError('output_changed')
    try:
        labels = {key: new[at:at+length].decode('utf-16-le') for key, (at, length) in LABELS.items()
                  if new[at:at+length] != old[at:at+length]}
        pixels = {key: icon_read(new[at:at+length], width, bits) for key, (at, length, width, bits) in ICONS.items()
                  if new[at:at+length] != old[at:at+length]}
        tabs = {key: tokyo_pe_tabs.decode(new, key) for key, (at, length) in tokyo_pe_tabs.FIELDS.items()
                if allow_tabs and new[at:at + length] != old[at:at + length]}
        canonical = authored(old, labels, pixels, tabs=tabs if allow_tabs else None)
    except (GameAssetError, UnicodeError, OSError, ValueError) as error:
        raise PatchError('output_changed') from error
    if canonical != new:
        raise PatchError('output_changed')
    tail = (size // BLOCK - 1) * BLOCK
    assert BLOCK <= size - tail <= CHUNK
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as stream:
        stream.write(MAGIC + pack('<QQ', size, size))
        for at in range(0, tail + 1, BLOCK):
            _check(checkpoint)
            length = size - tail if at == tail else BLOCK
            before, after = old[at:at+length], new[at:at+length]
            if length == BLOCK and before == after:
                stream.write(b'C' + pack('<QI', at, length))
            else:
                stream.write(b'X' + pack('<QI', at, length))
                stream.write(_xor(before, after))
            if progress:
                progress(at + length)
        stream.write(b'E')
    return {'original_sha256': STOCK['sha256'], 'output_sha256': sha256(new).hexdigest()}
