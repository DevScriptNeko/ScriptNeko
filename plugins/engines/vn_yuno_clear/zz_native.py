# SPDX-License-Identifier: GPL-3.0-only
"""Steam 912450 zz.scx. Preserve opaque islands by slot, without interpreting them."""
from dataclasses import replace
from hashlib import sha256

from plugins.vn_mages_sc3.scenario import Sc3Adapter
from scriptneko.sdk import Document, FormatError
from . import zz

VARIANT = 'yuno-stored-cpk-7-14-zz-native-v3'
TABLE_DIGEST = 'b3fe9ef3c4fea347c76cdece8f73908833356202f069932b64395a592a37d425'
HELD = frozenset(zz.HELD)


def require(ok):
    if not ok:
        raise FormatError('format', 'Expected the verified YU-NO zz.scx record layout')


def pointers(raw):
    require(type(raw) is bytes and zz.SIZE <= len(raw) <= zz.MAX_MEMBER)
    require(sha256(raw[:zz.TABLE]+raw[zz.END:zz.SIZE]).hexdigest() == zz.BODY)
    if len(raw) == zz.SIZE:
        require(sha256(raw[zz.TABLE:zz.END]).hexdigest() == TABLE_DIGEST)
    table = zz.INDEX.unpack_from(raw, zz.TABLE)
    require(len(set(table)) == len(table) and all(zz.END <= p < len(raw) for p in table))
    return table


def transform(buf, slot, pos, limit, *, native):
    # The SHA-bound original has only these layouts. No new SC3 opcodes
    # are accepted elsewhere. Zero controls have the same span in the
    # private parser view and are never emitted into the native string.
    start = pos

    def glyphs():
        nonlocal pos
        first = pos
        while pos < limit and 0x80 <= buf[pos] < 0xff:
            pos += 2
        require(first < pos <= limit)

    def island(tag):
        nonlocal pos
        stop = pos + len(tag)
        empty = bytes(len(tag))
        require(stop <= limit and buf[pos:stop] == (empty if native else tag))
        buf[pos:stop] = tag if native else empty
        pos = stop

    if slot in (104, 433):
        glyphs()
    island(b'\x14\x00\x00' if slot == 104 else b'\x1b\x00')
    glyphs()
    for _ in range({403: 2, 418: 1, 511: 1}.get(slot, 0)):
        island(b'\x07\x14')
        glyphs()
    require(pos+2 <= limit and buf[pos:pos+2] == b'\x03\xff' and pos+2-start <= 1024**2)
    return pos+2


def shadow(raw):
    table = pointers(raw)
    buf = bytearray(raw)
    limit = len(buf)
    for slot in sorted(range(len(table)), key=table.__getitem__, reverse=True):
        if slot in HELD:
            transform(buf, slot, table[slot], limit, native=False)
        limit = table[slot]
    return bytes(buf)


def check_append(before, after):
    old, new = pointers(before), pointers(after)
    require(before[:zz.TABLE] == after[:zz.TABLE] and before[zz.END:] == after[zz.END:len(before)])
    changed = [i for i in range(len(old)) if old[i] != new[i]]
    require(all(new[i] >= len(before) for i in changed))
    require((new[changed[0]] == len(before)) if changed else before == after)
    require(all(new[a] < new[b] for a, b in zip(changed, changed[1:])))
    return changed, new


class NativeZZ(Sc3Adapter):
    format_id = 'vn_yuno_clear:zz-native'

    def parse(self, raw, config):
        projected = super().parse(shadow(raw), config)
        return replace(projected, raw=raw, state=(sha256(raw).digest(), projected.state))

    def render(self, document, translations, config):
        require(type(document) is Document and self.parse(document.raw, config) == document)
        raw = document.raw
        inner = replace(document, raw=shadow(raw), state=document.state[1])
        rendered = super().render(inner, translations, config)
        if rendered == inner.raw:
            return raw
        result = bytearray(rendered)
        result[zz.END:len(raw)] = raw[zz.END:]
        changed, new = check_append(raw, bytes(result))
        for i, slot in enumerate(changed):
            if slot in HELD:
                limit = new[changed[i+1]] if i+1 < len(changed) else len(result)
                require(transform(result, slot, new[slot], limit, native=True) == limit)
        native = bytes(result)
        check_append(raw, native)
        require(self.parse(native, config).units == super().parse(rendered, config).units)
        return native

def validate_change(before, after):
    """Also check the native archive boundary when callers bypass the text adapter."""
    from plugins.vn_mages_sc3 import core
    changed, new = check_append(before, after)
    original, edited = shadow(before), shadow(after)
    try:
        index = core.scan(original)
        prior = {s.owner: region for s, region in zip(index.index.strings, index.regions, strict=True)}
        for j, slot in enumerate(changed):
            end = new[changed[j+1]] if j+1 < len(changed) else len(edited)
            fragment = edited[new[slot]:end]
            region = core.lex_region(fragment)
            require(not region.tail_bytes)
            require(core.control_signature(fragment, region) == core.control_signature(original, prior[slot]))
    except core.SC3Error as exc:
        raise FormatError('format', 'Invalid zz.scx replacement') from exc
