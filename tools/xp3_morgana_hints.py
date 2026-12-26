# SPDX-License-Identifier: GPL-3.0-only
"""Review one history close-button tooltip in a stock Fata Morgana or Requiem language archive.

This standalone editor exports a new copy outside the game. It never writes
the shared archive or accepts input from a previous export.
"""
import argparse
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
import re
import secrets
from struct import pack
import sys
import unicodedata
from zlib import adler32

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri.archive import XP3ArchiveCodec, _chunk
from plugins.vn_kirikiri.locale_xp3 import SLOTS
from scriptneko.game_library import paths
from scriptneko.sdk import GameAssetError


_MEMBER = 'system/Override.tjs'
_ORIGINAL = '9f49a8e1e541fb806672535ad3eeb3327949aaed8896873185389f2c088c2e90'
_JAPANESE = '1711db0acd921f7d3f62998f16603cbc2a4e7c2846b4591f76db62addba2ff26'
_PINS = {
    'morgana': {
        'en': _ORIGINAL, 'fr': _ORIGINAL, 'ja': _JAPANESE, 'ko': _ORIGINAL, 'pt-BR': _ORIGINAL,
        'it': 'beddbcb481224ba8fba889aa71da2820b442a7337ca6a462965007a66d6261f2',
        'ru': '8722baa0b1ad8f814c623c225e33c4281af8bf1d25776d92aa05d0073ce8361d',
        'zh-CN': '20aa7b6fc2fa3324116c5ad01113933b1037ec7ff76b50a609332591114d7ae7',
    },
    'requiem': {
        'en': _ORIGINAL, 'fr': _ORIGINAL, 'ja': _JAPANESE, 'ko': _ORIGINAL,
        'zh-CN': 'b00b73755cfdeb0d45c1f788224cba30af12c4d514f1a08da419411f7fd5fc96',
    },
}
_FIELD = re.compile(r'^;closeButtonHint = "([^"\\\r\n]{1,96})";\r$', re.MULTILINE)
_MAX_HINT = 96


def _check(value):
    if not value:
        raise ValueError('Expected the verified language archive and one plain history hint')


def _slot(title, locale):
    _check(locale in _PINS.get(title, {}))
    matched, = (s for s in SLOTS if s.title == title and s.locale == locale)
    _check(matched.path.startswith('data_') and matched.path.endswith('.xp3') and matched.size < 80 * 1024**2)
    return matched


def _safe(value):
    # Conservative single-line subset, excluding separators, markup, escapes,
    # hidden direction controls, substitutions and all literal delimiters.
    return (type(value) is str and 0 < len(value) <= _MAX_HINT and value == value.strip()
            and any(c.isalnum() for c in value) and value.isprintable()
            and all(c in ' .,:!?()-–—…。、！？：，（）' or unicodedata.category(c)[0] in 'LMN'
                    for c in value))


def _parts(raw, line):
    _check(type(raw) is bytes and 0 < len(raw) < 16 * 1024 and raw.startswith(b'\xff\xfe'))
    text = raw[2:].decode('utf-16-le', 'strict')
    _check('\0' not in text)
    match, = _FIELD.finditer(text)
    _check(text.count('\n', 0, match.start()) + 1 == line and _safe(match[1]))
    return text[:match.start(1)], match[1], text[match.end(1):]


def _changed(raw, pin, line, target):
    _check(sha256(raw).hexdigest() == pin and _safe(target))
    left, _, right = _parts(raw, line)
    modified = b'\xff\xfe' + (left + target + right).encode('utf-16-le')
    _check(_parts(modified, line) == (left, target, right))
    return modified


def _record(state):
    _check(not state.unknown and len(state.blocks) == 2)
    first, second = state.blocks
    _check(first.flag == 128 and not first.chunks and first.end == first.offset + 17
           and second.flag == 0 and second.end == state.size)
    _check(len(second.chunks) == len(state.records) and all(
        tag == b'File' and ordinal == i and body == state.records[i].raw
        for i, (tag, body, ordinal) in enumerate(second.chunks)))
    record, = (r for r in state.records if r.name == _MEMBER)
    _check(tuple(tag for tag, _, _ in record.chunks) == (b'info', b'segm', b'adlr'))
    _check(len(record.segments) == 1 and record.segments[0].method == 0
           and 0 < record.stored == record.original < 16 * 1024)
    return record


def _read_original(data, slot):
    _check(slot == _slot(slot.title, slot.locale))
    _check(type(data) is bytes and len(data) == slot.size and sha256(data).hexdigest() == slot.digest)
    stream = BytesIO(data)
    codec = XP3ArchiveCodec()
    state = codec.inspect(stream, {'variant': slot.variant}).state
    _check(state.signature.hex() == slot.signature)
    record = _record(state)
    raw = b''.join(codec._member_blocks(stream, record, slot.variant))
    _check(sha256(raw).hexdigest() == _PINS[slot.title][slot.locale])
    return state, record, raw


def _assemble(data, state, record, raw):
    # A single append and a new directory. No use of arbitrary edit keys,
    # paths, replacement scripts or unreviewed archive layouts.
    size = len(raw)
    info = record.chunks[0][1]
    entry = _chunk(b'File', _chunk(b'info', info[:4] + pack('<QQ', size, size) + info[20:])
                   + _chunk(b'segm', pack('<IQQQ', 0, len(data), size, size))
                   + _chunk(b'adlr', pack('<I', adler32(raw))))
    index = b''.join(entry if r is record else r.raw for r in state.records)
    _check(len(index) == state.blocks[1].end - state.blocks[1].offset - 9)
    offset = len(data) + size
    result = BytesIO()
    result.write(data[:11])
    result.write(pack('<Q', offset))
    result.write(memoryview(data)[19:])
    result.write(raw)
    result.write(pack('<BQQ', 128, 0, offset + 17))
    result.write(pack('<BQ', 0, len(index)))
    result.write(index)
    return result.getvalue()


def _verify(payload, data, slot, before, previous, raw):
    # Reopen the private result with the native layout parser. Its authority
    # here is the original stock digest plus the byte-for-byte proof below.
    _check(len(payload) == len(data) + len(raw) + 17 + before.blocks[1].end - before.blocks[1].offset)
    _check(payload[:11] == data[:11] and memoryview(payload)[19:len(data)] == memoryview(data)[19:])
    _check(payload[11:19] == pack('<Q', len(data) + len(raw)))
    stream = BytesIO(payload)
    codec = XP3ArchiveCodec()
    state = codec._parse(stream, variant=slot.variant)
    current = _record(state)
    _check(state.index_offset == len(data) + len(raw) and state.blocks[1].offset == state.index_offset + 17)
    _check(current.segments[0].offset == len(data) and current.original == len(raw))
    _check(current.chunks[0][1][20:] == previous.chunks[0][1][20:])
    for a, b in zip(before.records, state.records, strict=True):
        _check(a.name == b.name and a.flags == b.flags)
        if a is not previous:
            _check(a.raw == b.raw)
    _check(b''.join(codec._member_blocks(stream, current, slot.variant)) == raw)


def _edit(data, slot, target):
    state, record, old = _read_original(data, slot)
    line = 106 if slot.locale in ('ja', 'zh-CN') else 108
    updated = _changed(old, _PINS[slot.title][slot.locale], line, target)
    if updated == old:
        return data
    payload = _assemble(data, state, record, updated)
    _verify(payload, data, slot, state, record, updated)
    return payload


def _source(game, slot):
    names = [name.casefold() for name, _ in paths.directory_entries(game)]
    _check(names.count(slot.path) == 1)
    _check(not any(name.endswith(('.sig', '.signature', '.tjs')) or name.startswith(('patch', 'common'))
                   or name == Path(slot.path).stem for name in names))
    with paths.open_readonly(game, slot.path, prevent_changes=True, writable_parents=True) as f:
        ident = paths.file_identity(f)
        _check(ident['size'] == slot.size)
        data = f.read(slot.size + 1)
        _check(paths.file_identity(f) == ident and sha256(data).hexdigest() == slot.digest)
    return data, ident


def _separate(game, destination):
    base = paths.validated_local_root(destination)
    _check(not any(game.samefile(parent) for parent in (base, *base.parents)))
    return base


def _write(base, filename, data):
    _check(any(s.path == filename and s.locale in _PINS.get(s.title, {}) for s in SLOTS))
    name = 'Morgana-hint-' + secrets.token_hex(12)
    out = base / name
    if os.name == 'nt':
        with paths.pinned_directory(base):
            out.mkdir(mode=0o700)
            with paths.pinned_directory(out), (out / filename).open('xb') as f:
                _check(f.write(data) == len(data))
                f.flush()
                os.fsync(f.fileno())
    else:
        with paths._pinned_handle(base) as (_, directory):
            os.mkdir(name, mode=0o700, dir_fd=directory)
            child = os.open(name, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=directory)
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                with os.fdopen(os.open(filename, flags, 0o600, dir_fd=child), 'wb') as f:
                    _check(f.write(data) == len(data))
                    f.flush()
                    os.fsync(f.fileno())
            finally:
                os.close(child)
    return out


def run(game, destination, title, locale, *, ask=input, show=print):
    slot = _slot(title, locale)
    game = paths.validated_local_root(game)
    base = _separate(game, destination)
    data, identity = _source(game, slot)
    _, _, raw = _read_original(data, slot)
    line = 106 if locale in ('ja', 'zh-CN') else 108
    original = _parts(raw, line)[1]
    show(f'[{title} / {locale}] History close-button tooltip: {original}')
    value = ask('New hint, up to 96 characters (Enter cancels): ')
    if not value or value == original:
        show('No change. No file written.')
        return None
    _check(_safe(value))
    show(f'New hint: {value}')
    show(f'Only {slot.path} will be copied to a new folder. Combining this copy with another export is unsupported.')
    if ask('Type SAVE to create this local review copy: ') != 'SAVE':
        show('No file written.')
        return None
    payload = _edit(data, slot, value)
    _check(_source(game, slot) == (data, identity))
    folder = _write(_separate(game, base), slot.path, payload)
    with paths.open_readonly(folder, slot.path, prevent_changes=True, writable_parents=True) as f:
        _check(paths.file_identity(f)['size'] == len(payload))
        _check(sha256(payload).digest() == file_digest(f, 'sha256').digest())
    return folder / slot.path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Absolute installation folder containing the stock language archive')
    parser.add_argument('destination', type=Path, help='Existing absolute directory outside the installation')
    parser.add_argument('--title', choices=sorted(_PINS), required=True)
    parser.add_argument('--locale', choices=sorted(_PINS['morgana']), required=True)
    args = parser.parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error('Run in an interactive private terminal, without piping input or output.')
    try:
        path = run(args.game, args.destination, args.title, args.locale)
    except (KeyboardInterrupt, EOFError):
        print('Review cancelled.', file=sys.stderr)
        return 1
    except (GameAssetError, OSError, ValueError):
        print('Review failed. Use an original, unsigned, supported archive and a separate local folder.'
              ' Discard any unverified output.', file=sys.stderr)
        return 1
    if path:
        print(f'Verified local copy: {path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
