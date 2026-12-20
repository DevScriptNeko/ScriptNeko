# SPDX-License-Identifier: GPL-3.0-only
"""Separate compact writer variant for the exact, contiguous Tokyo Babel image mirror."""
from collections.abc import Mapping
from io import BytesIO

from .mpk import CONFIG, ENTRY, HEADER, MASK, MAX_ARCHIVE, MAX_MEMBER
from .mpk import aliases, emit, length

from .mirrored_mpk import MIRROR, MirroredTokyoMpk, check, verify_twins


def rewrite(codec, source, old_directory, old_end, members, replacements, output):
    original_cursor = output_cursor = HEADER.size
    start = HEADER.size
    encoded = bytearray(old_directory)
    rows = sorted([(name, offset, count, index) for name, (index, offset, count) in members.items() if count],
                  key=lambda row: row[1])
    sizes, input_pins = {}, {}
    for name, offset, count, index in rows:
        check(offset == original_cursor, "Tokyo Babel compact mirror requires physically contiguous bodies")
        original_cursor += count
        replacement = replacements.get(name)
        size = length(replacement) if replacement is not None else count
        check(0 < size <= MAX_MEMBER, "Tokyo Babel compact mirror body exceeds native limits")
        sizes[name] = size
        if replacement is not None:
            input_pins[name] = codec.transfer(replacement, 0, size)
        HEADER.pack_into(encoded, index*ENTRY.size + 32, output_cursor, size)
        output_cursor += size
    check(original_cursor == old_end and output_cursor + len(encoded) <= MAX_ARCHIVE,
          "Tokyo Babel compact mirror terminal directory moved past its limits")
    emit(output, HEADER.pack(output_cursor, len(members)))
    for name, extent, old_size, _ in rows:
        replacement = replacements.get(name)
        if replacement is None:
            witness = codec.transfer(source, extent, old_size)
            check(codec.transfer(source, extent, old_size, output) == witness,
                  "Tokyo Babel compact mirror source changed during copy")
        else:
            size = sizes[name]
            check(codec.transfer(replacement, 0, size, output) == input_pins[name] and length(replacement) == size,
                  "Tokyo Babel compact mirror replacement changed during copy")
        start += sizes[name]
    check(start == output_cursor, "Tokyo Babel compact mirror wrote an unexpected payload extent")
    emit(output, bytes(encoded).translate(MASK))


def compact(codec, source, index, replacements, output):
    check(isinstance(replacements, Mapping) and not aliases(source, output) and not length(output),
          "Tokyo Babel compact MPK rebuild requires independent streams and an empty output")
    fresh = codec.current(source, index, CONFIG)
    chosen = {}
    for key, stream in replacements.items():
        member = fresh.member(key)
        check(member.name != MIRROR and not aliases(stream, source) and not aliases(stream, output),
              "Only paired Tokyo Babel MGRs may be supplied for compact mirror output")
        size = length(stream)
        check(0 < size <= MAX_MEMBER, "Tokyo Babel compact mirror replacement exceeds its bounds")
        if size != member.size or codec.transfer(stream, 0, size) != codec.transfer(source, member.state.position, size):
            chosen[member.name] = stream
    if not chosen:
        codec.rebuild(source, fresh, {}, output, CONFIG)
        return
    mir, = [row for row in fresh.members if row.name == MIRROR]
    original, rebuilt = BytesIO(), BytesIO()
    codec.read_member(source, fresh, mir.key, original, CONFIG)
    inner_end, inner_raw, inner = verify_twins(codec, source, fresh, original, require_original=True)
    rewrite(codec, original, inner_raw, inner_end, inner, chosen, rebuilt)
    check(length(rebuilt) <= MAX_MEMBER, "Tokyo Babel compact nested mirror exceeds its native member limits")
    outer = {row.name: (row.state.record//ENTRY.size, row.state.position, row.size) for row in fresh.members}
    rewrite(codec, source, fresh.state.directory, fresh.state.index, outer, {**chosen, MIRROR: rebuilt}, output)
    codec.current(source, fresh, CONFIG)


class CompactMirroredTokyoMpk(MirroredTokyoMpk):
    """Compact implementation of the already verified logical member projection."""

    codec_id = "vn_propeller_plain:tokyo-mirrored-compact-mpk"
    config = {"variant": "tokyo-babel-mirrored-compact-propeller-mpk-v1"}

    def rebuild(self, source, index, replacements, output, config):
        compact(self.codec, source, self._base(source, index, config), replacements, output)
