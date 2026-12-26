# SPDX-License-Identifier: GPL-3.0-only
"""Checked native Chrono Jotter XP3 revisions with a single stock prefix."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import FormatError, RasterImageCodec

from .locale_xp3 import _Stock


@dataclass(frozen=True)
class Edition:
    size: int
    pointer: int
    signature: str
    digest: str
    language: str = ''


_DATA = (1887121650, 1887064495,
         'cd4925052b8fccbec43b835cdc406bbdf1116ffa7005df6d9ce8dffeecf22b6c',
         'bd416a5fd48c97a4f0920356bdeb6a8fb2948470b9e04609ad0955f14be4731b')
VARIANTS = {
    'chrono-local-data-en-v1': Edition(*_DATA, 'en'),
    'chrono-local-data-zh-CN-v1': Edition(*_DATA, 'zh-CN'),
    'chrono-local-face-v1': Edition(
        1493388018, 1493367920, '04a58ae8daf8fec2374ef3205af113320d9dea7e693b0f20b7c16e7e961fe456',
        '0bc7645ca4f788df0d619f57cb0e032296f1a76fe2ffdf6e9c0033b13f0d4c73'),
    'chrono-local-others-v1': Edition(
        1614223038, 1614211513, 'd1254d8f5010d9b985aa80b54cd64455478b7feb70d244ab70eec192323408d8',
        '7ae7c88f435ec8f4c499ea09931a5b421cceaf09f949d2f03f22ff9097447f19'),
    'chrono-local-rule-v1': Edition(
        1186059821, 1186050542, 'c675edbaf3bffd8c9d4b27f4b500655ed3a42369db43ee060e21bea7f7284e42',
        '418c722ff7bf5a9aa3823ff5ec6c696c769bc27e9300919341c0ee8bec4bc741'),
}
GROWTH = 128 * 1024**2
_STOCK = {'variant': 'standard-unprotected-v1'}


def _require(ok):
    if not ok:
        from .archive import _fail
        _fail('variant', 'Expected a checked single-generation Chrono Jotter XP3 export')


def _parser(language, ordinal):
    """Ordinals are valid only after the complete stock and directory checks."""
    from .chrono_conditional_speakers import ChronoAdjacentRoles, ChronoInterfaceRoles
    from .chrono_jotter_direct_ui import ChronoInterface
    from .scenario import KagScenario

    ui = ChronoInterface
    role = ChronoInterfaceRoles
    cfg = {'encoding': 'utf-16-le', 'variant': 'chrono-direct-interface-literals-v1'}

    def interface(cls, mode, body='none'):
        return cls(), dict(cfg, mode=mode, body=body)

    if language == 'zh-CN':
        if ordinal == 1649:
            return interface(ui, 'system-string-zh-cn')
        if ordinal == 2059:
            return interface(ui, 'selection-menu')
        if ordinal in (1929, 1936, 1937, 1939):
            return interface(role, 'script', 'anonymous')
    elif language == 'en':
        if ordinal == 1640:
            return interface(ui, 'nameplates')
        if ordinal == 1649:
            return interface(ui, 'system-string-en')
        if ordinal == 1665:
            return KagScenario(), dict(cfg, variant='kag-text-v1')
        if ordinal in (1900, 1902, 1910, 1914, 1915, 1916, 1924):
            return ChronoAdjacentRoles(), dict(cfg, variant='chrono-adjacent-speaker-v1')
        if ordinal in (1897, 1912, 1927, 1928, 1933):
            return interface(role, 'chapter', 'anonymous')
        if ordinal in (1895, 1896, 1898, 1899, 1901, 1946):
            return interface(role, 'script-flags', 'adjacent')
        if ordinal in (1941, 1948):
            return interface(role, 'script-effects', 'anonymous')
        if ordinal in (1905, 1913, 1923, 1930, 1935, 1940):
            return interface(ui, 'script', 'adjacent')
        if ordinal == 1944:
            return interface(role, 'script', 'anonymous')
        if ordinal in (1903, 1904, 1906, 1907, 1908, 1909, 1911, 1917, 1918,
                       1919, 1920, 1921, 1922, 1925, 1926, 1942, 1943, 1945, 1947):
            return interface(role, 'script', 'adjacent')
    return None


def _limit(name):
    if name.endswith(('.ks', '.tjs')):
        return 4 * 1024**2
    if name.endswith('.jpg'):
        return 24 * 1024**2
    if name.endswith('.png'):
        return 32 * 1024**2
    return 0


def _edit(edition, ordinal, name, old, raw):
    from .archive import _fail
    _require(0 < len(raw) <= _limit(name) and old != raw)
    if name.endswith('.png'):
        from .wee3_revision import verified_png
        _require(len(raw) >= 33 and raw[:24] == old[:24])
        codec = RasterImageCodec('vn_kirikiri:png')
        config = {'format': 'png'}
        verified_png(codec, config, codec.decode(old, config), codec.decode(raw, config))
    elif name.endswith('.jpg'):
        from .seven_days_jpeg import SevenDaysJpeg
        config = SevenDaysJpeg.stock_config(old)
        _require(raw.endswith(b'\xff\xd9') and SevenDaysJpeg.stock_config(raw)['layout_sha256']
                 == config['layout_sha256'])
    else:
        route = _parser(edition.language, ordinal)
        _require(route)
        parser, config = route
        try:
            a = parser.parse(old, config)
            b = parser.parse(raw, config)
            _require(len(a.units) == len(b.units))
            edits = {}
            for left, right in zip(a.units, b.units, strict=True):
                _require((left.key, left.speaker) == (right.key, right.speaker))
                if left.source != right.source:
                    edits[left.key] = right.source
            _require(edits and parser.render(a, edits, config) == raw)
        except FormatError:
            _fail('document_integrity', 'Invalid revised Chrono Jotter script')


def _records(codec, stream, state, stock, base, edition):
    _require(len(state.records) == len(base.records) and len(base.blocks) == len(state.blocks) == 1
             and base.blocks[0].flag == state.blocks[0].flag == 1 and not base.unknown and not state.unknown)
    pending = {}
    cursor = edition.size
    for ordinal, (old, new) in enumerate(zip(base.records, state.records, strict=True)):
        codec._check()
        if old.raw == new.raw:
            continue
        _require(old.name == new.name and old.flags == new.flags == 0
                 and 0 < new.original == new.stored <= _limit(old.name)
                 and tuple(c[0] for c in new.chunks) == tuple(c[0] for c in old.chunks)
                 and all(a[1][20:] == b[1][20:] for a, b in zip(old.chunks, new.chunks) if a[0] == b'info')
                 and all(a[1] == b[1] for a, b in zip(old.chunks, new.chunks) if a[0] == b'time')
                 and len(new.segments) == 1 and new.segments[0].method == 0
                 and new.segments[0].offset == cursor and cursor + new.stored <= state.index_offset)
        raw = b''.join(codec._decoded_blocks(stream, new))
        original = b''.join(codec._decoded_blocks(stock, old))
        _edit(edition, ordinal, old.name, original, raw)
        pending[f'member-{ordinal:06d}'] = BytesIO(raw)
        cursor += new.stored
    _require(cursor > edition.size and state.index_offset == state.blocks[0].offset == cursor
             and state.blocks[0].end == state.size)
    return pending


def verify(codec, source, index):
    state = index.state
    edition = VARIANTS[state.variant]
    _require(edition.size <= state.size <= min(2 * 1024**3, edition.size + GROWTH))
    stock = _Stock(source, edition.size, edition.pointer)
    base = codec.inspect(stock, _STOCK)
    _require(base.state.signature.hex() == edition.signature)
    digest = sha256()
    for block in codec._blocks(stock, 0, edition.size):
        digest.update(block)
    _require(digest.hexdigest() == edition.digest)
    if edition.size == state.size:
        _require(state.signature.hex() == edition.signature)
        return stock, base, {}
    return stock, base, _records(codec, source, state, stock, base.state, edition)


class _VerifiedOutput:
    """Check that the stock body actually written still matches its pin."""
    def __init__(self, output, edition):
        self.output = output
        self.edition = edition
        self.digest = sha256()
        self.pos = 0

    def seek(self, pos, whence=0):
        return self.output.seek(pos, whence)

    def tell(self):
        return self.output.tell()

    def write(self, data):
        lo, hi = self.pos, self.pos + len(data)
        _require(lo == self.tell() and hi <= min(2 * 1024**3, self.edition.size + GROWTH))
        if lo < self.edition.size:
            body = data[:self.edition.size-lo]
            left, right = max(lo, 11), min(hi, 19)
            if right > left:
                pointer = self.edition.pointer.to_bytes(8, 'little')
                body = body[:left-lo] + pointer[left-11:right-11] + body[right-lo:]
            self.digest.update(body)
        self.pos = hi
        return self.output.write(data)


def rebuild(codec, source, index, replacements, output, config):
    from .archive import _aliases, _empty_output, _size
    proof = codec._checked(source, index, config)
    _empty_output(source, output)
    _require(isinstance(replacements, Mapping))
    edition = VARIANTS[proof[9]]
    stock, base, pending = verify(codec, source, codec._index_from_facts(proof))
    changed = False
    seen = set()
    budget = sum(len(v.getbuffer()) for v in pending.values())
    for key in replacements:
        member = codec._selected_record(proof, key)
        _require(key not in seen)
        seen.add(key)
        stream = replacements[key]
        _require(not _aliases(source, stream) and not _aliases(output, stream))
        size = _size(stream)
        _require(0 < size <= _limit(member.name))
        raw = codec._read(stream, 0, size)
        if raw == b''.join(codec._decoded_blocks(source, member)):
            continue
        old = b''.join(codec._decoded_blocks(stock, base.member(key).state))
        if key in pending:
            budget -= len(pending.pop(key).getbuffer())
        if old != raw:
            budget += size
            _require(budget <= GROWTH)
            _edit(edition, int(key[7:]), member.name, old, raw)
            pending[key] = BytesIO(raw)
        changed = True
    _require(codec._checked(source, index, config) == proof)
    verified = _VerifiedOutput(output, edition)
    if changed:
        codec._rebuild(stock, base, pending, verified, _STOCK, edition.size + GROWTH)
    else:
        codec._rebuild(source, index, {}, verified, config, edition.size + GROWTH)
    _require(verified.pos >= edition.size and verified.digest.hexdigest() == edition.digest)
    _require(codec._checked(source, index, config) == proof)
