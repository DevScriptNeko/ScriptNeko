# SPDX-License-Identifier: GPL-3.0-only
"""Private writer for synchronized images in Tokyo Babel's duplicated k.mpk."""
from hashlib import sha256
from io import BytesIO
from collections.abc import Mapping

from .mpk import CONFIG, ENTRY, HEADER, MASK, MAX_ARCHIVE, MAX_MEMBER
from .mpk import PropellerMpk, aliases, emit, fail, length, read
from scriptneko.sdk import ArchiveIndex


MIRROR = ".mpk"
STOCK_INNER = "2e7115961e73b48d855c35fc22bef634e4c5104cc1e9a9113c373a21969ebd08"
MEMBER_COUNT = 212
CODEC_ID = "vn_propeller_plain:tokyo-mirrored-mpk"
MIRROR_CONFIG = {"variant": "tokyo-babel-mirrored-propeller-mpk-v1"}


def check(flag, detail):
    if not flag:
        fail("layout", detail)


def directory(source):
    end = length(source)
    offset, count = HEADER.unpack(read(source, 0, HEADER.size))
    check(count == MEMBER_COUNT and offset + count*ENTRY.size == end and offset > HEADER.size,
          "Unexpected terminal directory for the nested Tokyo Babel MPK")
    raw = read(source, offset, count*ENTRY.size).translate(MASK)
    members, ranges = {}, []
    for record, (filename, start, size) in enumerate(ENTRY.iter_unpack(raw)):
        name, terminator, pad = filename.partition(b"\0")
        check(terminator and not any(pad) and name.startswith(b"\\"),
              "Unexpected native name in the nested Tokyo Babel MPK")
        try:
            name = name[1:].decode("ascii")
        except UnicodeDecodeError:
            fail("layout", "Unexpected non-ASCII Tokyo Babel MPK member")
        check(name not in members and (name == MIRROR or
              name.endswith(".mgr") and "\\" not in name and "/" not in name),
              "Unexpected native member in the nested Tokyo Babel MPK")
        if name == MIRROR:
            check((start, size) == (HEADER.size, 0), "Tokyo Babel MPK empty mirror marker changed")
        else:
            check(0 < size <= MAX_MEMBER and HEADER.size <= start <= offset-size,
                  "Tokyo Babel MPK member exceeds the nested carrier")
            ranges.append((start, start+size))
        members[name] = (record, start, size)
    ranges.sort()
    check(all(left[1] <= right[0] for left, right in zip(ranges, ranges[1:])), "Overlapping Tokyo Babel MPK members")
    check(MIRROR in members, "Tokyo Babel MPK empty mirror marker missing")
    return offset, raw, members


def verify_twins(codec, outer, outer_idx, inner, *, require_original=False):
    offset, raw, local = directory(inner)
    if require_original:
        check(sha256(inner.getbuffer()).hexdigest() == STOCK_INNER,
              "Tokyo Babel nested stock MPK differs from its qualified baseline")
    keyed = {member.name: member for member in outer_idx.members}
    check(set(local) == set(keyed), "Tokyo Babel MPK mirror names differ from the source")
    for name, (_, start, size) in local.items():
        if name == MIRROR:
            continue
        native = keyed[name]
        check(native.size == size and codec.transfer(inner, start, size)
              == codec.transfer(outer, native.state.position, size), "Tokyo Babel MGR mirror differs from its twin")
    return offset, raw, local


def variant_rebuild(codec, source, index, replacements, output):
    mirrored, = [entry for entry in index.members if entry.name == MIRROR]
    inner, rebuilt = BytesIO(), BytesIO()
    codec.read_member(source, index, mirrored.key, inner, CONFIG)
    position, old_directory, local = verify_twins(codec, source, index, inner, require_original=True)
    additions = []
    revised_directory = bytearray(old_directory)
    for key, stream in replacements.items():
        native = index.member(key)
        check(native.name != MIRROR and not aliases(stream, source) and not aliases(stream, output),
              "Nested Tokyo Babel MPK can be edited only through its paired MGR asset")
        record, old_start, old_size = local[native.name]
        size = length(stream)
        check(0 < size <= MAX_MEMBER and position + size + len(old_directory) <= min(MAX_MEMBER, MAX_ARCHIVE),
              "Tokyo Babel synchronized MPK exceeds its existing archive bounds")
        digest = codec.transfer(stream, 0, size)
        if size == old_size and digest == codec.transfer(inner, old_start, old_size):
            continue
        HEADER.pack_into(revised_directory, record*ENTRY.size + 32, position, size)
        additions.append((stream, size, digest))
        position += size
    if not additions:
        codec.rebuild(source, index, replacements, output, CONFIG)
        return
    emit(rebuilt, HEADER.pack(position, MEMBER_COUNT))
    codec.transfer(inner, HEADER.size, length(inner)-HEADER.size-len(old_directory), rebuilt)
    for stream, size, digest in additions:
        check(codec.transfer(stream, 0, size, rebuilt) == digest and length(stream) == size,
              "Tokyo Babel graphic changed during the paired write")
    emit(rebuilt, bytes(revised_directory).translate(MASK))
    codec.rebuild(source, index, {**replacements, mirrored.key: rebuilt}, output, CONFIG)


def independently_read_twins(codec, stream, expected_untouched):
    index = codec.inspect(stream, CONFIG)
    mirrored, = [entry for entry in index.members if entry.name == MIRROR]
    inner = BytesIO()
    codec.read_member(stream, index, mirrored.key, inner, CONFIG)
    _, _, nested = verify_twins(codec, stream, index, inner)
    for member in index.members:
        if member.name in expected_untouched:
            check(codec.transfer(stream, member.state.position, member.size) == expected_untouched[member.name],
                  "An unedited Tokyo Babel graphic changed")
    return len(nested) - 1, nested[MIRROR]


class MirroredTokyoMpk:
    """Expose the normal first-party MPK projection with paired writes to k.mpk."""

    api_version = 1
    codec_id = CODEC_ID
    version = "1.0.0"
    can_write = True
    batch_read_api_version = 1
    config = MIRROR_CONFIG

    def __init__(self, checkpoint=None):
        self.codec = PropellerMpk(checkpoint)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.config:
            fail("config", "Select the exact synchronized Tokyo Babel MPK representation")

    def inspect(self, source, config):
        self.validate_config(config)
        stock = self.codec.inspect(source, CONFIG)
        check(len(stock.members) == MEMBER_COUNT and len([entry for entry in stock.members
              if entry.name == MIRROR]) == 1, "Invalid synchronized Tokyo Babel MPK outer index")
        # The physically duplicated archive is representation metadata. The
        # SDK's editable asset view contains each logical MGR exactly once.
        return ArchiveIndex(self.codec_id, self._visible(stock), stock)

    @staticmethod
    def _visible(stock):
        return tuple(entry for entry in stock.members if entry.name != MIRROR)

    def _base(self, source, index, config):
        self.validate_config(config)
        check(type(index) is ArchiveIndex and index.codec_id == self.codec_id
              and type(index.state) is ArchiveIndex and index.members == self._visible(index.state),
              "Invalid synchronized Tokyo Babel MPK snapshot")
        return self.codec.current(source, index.state, CONFIG)

    def read_member(self, source, index, key, output, config):
        baseline = self._base(source, index, config)
        index.member(key)
        self.codec.read_member(source, baseline, key, output, CONFIG)

    def read_members(self, source, index, keys, open_output, config):
        baseline = self._base(source, index, config)
        for key in keys:
            index.member(key)
        self.codec.read_members(source, baseline, keys, open_output, CONFIG)

    def rebuild(self, source, index, replacements, output, config):
        baseline = self._base(source, index, config)
        check(isinstance(replacements, Mapping) and not aliases(source, output) and not length(output),
              "Synchronized Tokyo Babel rebuild requires independent streams and an empty output")
        if replacements:
            variant_rebuild(self.codec, source, baseline, replacements, output)
        else:
            self.codec.rebuild(source, baseline, {}, output, CONFIG)
