# SPDX-License-Identifier: GPL-3.0-only
"""Edit shared save-slot chapter captions for one exact Seven Days edition.

Run from the ScriptNeko source tree. Stock data.xp3 is
read-only. Export always requires a separate directory and a new filename.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root), str(root / 'src')]

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.game_library.paths import open_readonly, validated_local_root
from scriptneko.sdk import FormatError, Invocation
from scriptneko.sdk._scope import invocation_scope


FILE = 'gsys/scn/bookmark.ks'
ORIGINAL = '743027e7084e2ad402a03f9b5bdbb35377a6a36af0c443191b73f28f137a4f75'
SIGNATURE = 'bf19ed646bd3994b898e20c89f309d187677c7771d4fe91d26d63067fc156a81'
STOCK_SCRIPT = 'cb55a8d9f89643a3d7ba065b069f28d60ab8d0a06470132e624d05a327f3c109'
SIZE = 1256727277
CFG = {'variant': CHAIN_VARIANT}
SHAPE = 'df7b916a611fc5b15b7a3a4d70a34e33ad44a49ec42e4d3596adfe1fc189712c'
REPEATS = {369: 305, 377: 301, 379: 297}
CASE = re.compile(r'[ \t]*case "([^"\\\r\n]+)":\s*')
OUTPUT = re.compile(r'[ \t]*return "([^"\\\r\n]+)";\s*')
LIMIT = 128 * 1024


def require(ok):
    if not ok:
        raise FormatError('structure', 'Unexpected Seven Days shared caption data')


def valid(value):
    return (type(value) is str and 0 < len(value) <= 128 and value.strip() == value
            and value.isprintable() and any(c.isalnum() for c in value)
            and not any(c in value for c in '"\\[]&%{}$@;\x60'))


def _inspect(raw):
    require(type(raw) is bytes and 0 < len(raw) <= LIMIT and raw.startswith(b'\xff\xfe'))
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid UTF-16LE bookmark') from exc
    require('\0' not in text and '\ufeff' not in text)
    lines = text.splitlines(keepends=True)
    require(len(lines) >= 409)
    slots, labels, seen, repeats = [], {}, {}, {}
    for row in range(257, 384, 2):
        test = CASE.fullmatch(lines[row - 2])
        result = OUTPUT.fullmatch(lines[row - 1])
        require(test and result and valid(result[1]))
        origin = seen.setdefault(test[1], row)
        key = f'caption-{origin:03d}'
        if origin != row:
            repeats[row] = origin
            require(result[1] == labels[key])
        labels[key] = result[1]
        a, b = result.span(1)
        slots.append((key, row, a, b))
        line = lines[row - 1]
        lines[row - 1] = line[:a] + '\0' + line[b:]
    require(repeats == REPEATS and len(labels) == 61 and len(slots) == 64)
    masked = b'\xff\xfe' + ''.join(lines).encode('utf-16-le')
    require(sha256(masked).hexdigest() == SHAPE)
    return text.splitlines(keepends=True), slots, labels


def parse(raw):
    return _inspect(raw)[2]


def render(raw, edits):
    lines, slots, labels = _inspect(raw)
    require(type(edits) is dict and edits.keys() <= labels.keys())
    for key, row, a, b in slots:
        if key in edits:
            value = edits[key]
            require(valid(value))
            line = lines[row - 1]
            lines[row - 1] = line[:a] + value + line[b:]
    body = b'\xff\xfe' + ''.join(lines).encode('utf-16-le')
    require(parse(body) == labels | edits)
    return body


def stock(src):
    src.seek(0, 2)
    require(src.tell() == SIZE)
    src.seek(0)
    require(sha256_stream(src, SIZE) == ORIGINAL)
    codec = XP3ArchiveCodec()
    idx = codec.inspect(src, CFG)
    require(idx.state.signature.hex() == SIGNATURE and not any(m.flags for m in idx.state.records))
    matches = [m for m in idx.members if m.name == FILE]
    require(len(matches) == 1 and 0 < matches[0].size <= LIMIT)
    member = matches[0]
    out = BytesIO()
    codec.read_member(src, idx, member.key, out, CFG)
    body = out.getvalue()
    require(sha256(body).hexdigest() == STOCK_SCRIPT)
    return codec, idx, member, body


def sha256_stream(stream, count, prefix=b''):
    h = sha256(prefix)
    while count:
        block = stream.read(min(count, 1024**2))
        require(block)
        h.update(block)
        count -= len(block)
    return h.hexdigest()


def verify(dst, header, index, changed):
    dst.seek(0)
    require(dst.read(11) == header[:11])
    dst.seek(19)
    require(sha256_stream(dst, SIZE-19, header) == ORIGINAL)
    codec = XP3ArchiveCodec()
    fresh = codec.inspect(dst, CFG)
    require(len(fresh.state.records) == len(index.state.records))
    seen = set()
    for before, after in zip(index.members, fresh.members, strict=True):
        require((before.name, before.key) == (after.name, after.key))
        if before.key in changed:
            seen.add(before.key)
            out = BytesIO()
            codec.read_member(dst, fresh, after.key, out, CFG)
            require(out.getvalue() == changed[before.key].getvalue())
            if before.name == FILE:
                parse(out.getvalue())
        else:
            require(before.state.raw == after.state.raw)
    require(seen == changed.keys())
    return fresh


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('extract', 'build'))
    p.add_argument('game', type=Path, help='Directory containing the unmodified data.xp3')
    p.add_argument('json', type=Path, help='UTF-8 shared caption file')
    p.add_argument('--output', type=Path, help='New full XP3 for build only')
    args = p.parse_args()
    require(bool(args.output) == (args.action == 'build'))
    root = validated_local_root(args.game.resolve(strict=True))
    out = (args.output or args.json).resolve()
    require(not out.exists() and not out.is_relative_to(Path(root)))
    require(out.suffix.lower() == ('.xp3' if args.output else '.json'))
    with open_readonly(root, 'data.xp3') as src:
        codec, idx, member, body = stock(src)
        if args.action == 'extract':
            with out.open('x', encoding='utf-8') as fp:
                json.dump(parse(body), fp, indent=2, ensure_ascii=False)
            return
        with args.json.open('rb') as fp:
            raw = fp.read(LIMIT+1)
        require(len(raw) <= LIMIT)
        edits = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
        rebuilt = render(body, edits)
        replacements = {member.key: BytesIO(rebuilt)} if rebuilt != body else {}
        src.seek(0)
        header = src.read(19)
        with out.open('xb') as dst:
            codec.rebuild(src, idx, replacements, dst, CFG)
        with out.open('rb') as dst:
            verify(dst, header, idx, replacements)
            if not replacements:
                dst.seek(0)
                require(sha256_stream(dst, SIZE) == ORIGINAL)
    print('Verified shared captions. In-game rendering untested.')


if __name__ == '__main__':
    with invocation_scope(Invocation(surface='game_asset', readonly=True)):
        cli()
