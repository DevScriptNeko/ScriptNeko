# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Nightshade Windows template text and an existing-v2 stock delta."""
from gzip import GzipFile
from hashlib import sha256
from struct import iter_unpack, pack, pack_into

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC, _check, _xor
from scriptneko.game_patches.errors import PatchError
from .nightshade_shell_wire_core import shell_pixels, validated_shell_export
from .nightshade_static_labels import MESSAGES, WINDOWS
from scriptneko.sdk import GameAssetError


PROFILE = ('profile_nightshade_localization:en-native-prepared-rmd-and-windows-dialogs-v1', '1.3.4')
QUIT_PROFILE = ('profile_nightshade_localization:en-native-prepared-rmd-and-windows-dialogs-v2', '1.3.5')
QUIT_FIELD = 'quit-prompt'
QUIT_OFFSET = 532284
QUIT_BYTES = 14
SHELL_PROFILE = ('profile_nightshade_localization:en-native-prepared-rmd-and-windows-shell-v1', '1.3.6')
STATIC_LABEL_PROFILE = ('profile_nightshade_localization:en-native-prepared-rmd-and-referenced-windows-labels', '1.3.7')
SUPPORTED_PROFILES = (PROFILE, QUIT_PROFILE, SHELL_PROFILE, STATIC_LABEL_PROFILE)
EXE = 'Nightshade.exe'
STOCK = {'size': 1200640, 'sha256': 'ef6636a3651c1c7e907595e6ac84851ae3fc1eefd508f26bac6020e50b33441c'}
CHECKSUM = 376
FIELDS = {'102-title': (1196982, 14), '102-button-1002': (1197052, 34),
          '107-title': (1198278, 20), '107-button-1007': (1198520, 20)}


def checksum(raw):
    view = memoryview(raw)
    ranges = (view[:CHECKSUM], view[CHECKSUM + 4:])
    total = sum(word for area in ranges for (word,) in iter_unpack('<H', area))
    while total > 0xffff:
        total = (total & 0xffff) + (total >> 16)
    return total + len(raw)


def edit(stock, labels, *, quit_prompt=False, shell_export=None, extended_labels=False):
    if len(stock) != STOCK['size'] or sha256(stock).hexdigest() != STOCK['sha256']:
        raise GameAssetError('source_fingerprint', 'Select the exact unsigned Nightshade executable')
    windows = FIELDS | WINDOWS if extended_labels else FIELDS
    messages = {QUIT_FIELD: (QUIT_OFFSET, QUIT_BYTES)} if quit_prompt else {}
    if extended_labels:
        messages.update(MESSAGES)
    available = windows.keys() | messages.keys()
    if type(labels) is not dict or not labels or not labels.keys() <= available:
        raise GameAssetError('invalid', 'Supply the exact Nightshade window label identities')
    shell = stock if shell_export is None else validated_shell_export(stock, shell_export, CHECKSUM, checksum)
    target = bytearray(shell)
    for key, value in labels.items():
        if key in messages:
            offset, length = messages[key]
            try:
                printable = type(value) is str and value.isprintable() and value.strip()
                prompt = value.encode('cp932') if printable and (key == QUIT_FIELD or '%' not in value) else b''
            except UnicodeError:
                prompt = b''
            if not 0 < len(prompt) <= length or stock[offset + length] != 0:
                raise GameAssetError('invalid', 'Nightshade messages must fit a fixed field of printable CP932 bytes')
            target[offset:offset + length] = prompt.ljust(length, b' ')
            continue
        offset, length = windows[key]
        try:
            valid = type(value) is str and value.strip() and all(char.isprintable() for char in value)
            encoded = value.encode('utf-16-le') if valid else b''
        except UnicodeError:
            encoded = b''
        if len(encoded) != length:
            raise GameAssetError('invalid', 'Nightshade window labels must preserve their exact UTF-16 width')
        target[offset:offset + length] = encoded
    if target == shell:
        raise GameAssetError('invalid', 'The Nightshade window labels have no edits')
    pack_into('<I', target, CHECKSUM, checksum(target))
    return bytes(target)


def applies(profile, name, path):
    if (profile.get('profile_id'), profile.get('version')) not in SUPPORTED_PROFILES or EXE not in (name, path):
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def encode(original, target, output, *, name, original_size, output_size, checkpoint=None, progress=None,
           quit_prompt=False, shell_pictures=False, extended_labels=False):
    limit = STOCK['size']
    if name != EXE or (original_size, output_size) != (limit, limit):
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    old = original.read(limit + 1)
    if len(old) != limit or sha256(old).hexdigest() != STOCK['sha256']:
        raise PatchError('source_changed')
    _check(checkpoint)
    new = target.read(limit + 1)
    if len(new) != limit:
        raise PatchError('output_changed')
    try:
        windows = FIELDS | WINDOWS if extended_labels else FIELDS
        changed = {key: new[offset:offset + length].decode('utf-16-le')
                   for key, (offset, length) in windows.items()
                   if new[offset:offset + length] != old[offset:offset + length]}
        quit_range = slice(QUIT_OFFSET, QUIT_OFFSET + QUIT_BYTES)
        if quit_prompt and new[quit_range] != old[quit_range]:
            changed[QUIT_FIELD] = new[quit_range].decode('cp932').rstrip(' ')
        if extended_labels:
            for key, (offset, length) in MESSAGES.items():
                span = slice(offset, offset + length)
                if new[span] != old[span]:
                    changed[key] = new[span].decode('cp932').rstrip(' ')
        shell = None
        if shell_pictures:
            pixels = bytearray(shell_pixels(old, new))
            if pixels != old:
                pack_into('<I', pixels, CHECKSUM, checksum(pixels))
                shell = bytes(pixels)
        canonical = edit(old, changed, quit_prompt=quit_prompt, shell_export=shell,
                         extended_labels=extended_labels) if changed else shell
    except (GameAssetError, UnicodeError) as error:
        raise PatchError('output_changed') from error
    if canonical != new:
        raise PatchError('output_changed')
    tail = (limit // BLOCK - 1) * BLOCK
    assert BLOCK <= limit - tail <= CHUNK
    with GzipFile(fileobj=output, mode='wb', compresslevel=6, mtime=0, filename='') as stream:
        stream.write(MAGIC + pack('<QQ', limit, limit))
        for offset in range(0, tail + 1, BLOCK):
            _check(checkpoint)
            length = limit - tail if offset == tail else BLOCK
            baseline, edited = old[offset:offset + length], new[offset:offset + length]
            if length == BLOCK and baseline == edited:
                stream.write(b'C' + pack('<QI', offset, length))
            else:
                stream.write(b'X' + pack('<QI', offset, length))
                stream.write(_xor(baseline, edited))
            if progress:
                progress(offset + length)
        stream.write(b'E')
    return {'original_sha256': STOCK['sha256'], 'output_sha256': sha256(new).hexdigest()}
