# SPDX-License-Identifier: GPL-3.0-only
"""Keep all 307 exact LIN copies inside ten hidden script banks synchronized."""

from collections import defaultdict, Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import unpack_from
from scriptneko.sdk import ArchiveIndex, FormatError, GameAssetError
from plugins.vn_agar.batch_archive import BatchedAgarWadCodec
from plugins.vn_agar.archive import _length
from plugins.vn_agar.pak import DanganPakCodec, VARIANT as PAK
from .texts import LIN, Lin

CONFIG = {"variant": "dr1-stock-1312478-ordered-mirrors-v1", "name_encoding": "utf-8"}
HASH = "429780c114004bbc57a4eb4d7eb7cd94364aec56bc85ec231bf0acb869780e76"
BANKS = frozenset(f"Dr1/data/us/script/script_pak_e0{i}.pak" for i in range(10))
PAIR = frozenset(f"Dr1/data/us/script/e06_00{i}_153.lin" for i in (0, 7))


def check(ok):
    if not ok:
        raise GameAssetError(
            "layout", "Unexpected DR1 native mirror or source identity"
        )


@dataclass(frozen=True)
class Snapshot:
    native: ArchiveIndex
    visible: tuple


def visible(native):
    check(
        type(native) is ArchiveIndex
        and {m.name for m in native.members if m.name in BANKS} == BANKS
    )
    return tuple(m for m in native.members if m.name not in BANKS)


def routes(banks, by_body):
    count = ambiguous = 0
    codec = DanganPakCodec()
    for name, data in banks.items():
        ix = codec.inspect(BytesIO(data), {"variant": PAK})
        check(ix.state.changed_safe)
        for child in ix.members:
            a = child.state.offset
            check(16 <= child.size <= 128 * 1024)
            n = unpack_from("<I", data, a + 12)[0]
            check(
                16 <= n <= child.size
                and child.size - n in (0, 4, 8, 12)
                and not any(data[a + n : a + child.size])
            )
            line = data[a : a + n]
            owners = by_body.get(line, ())
            if len(owners) != 1:
                check(
                    name.endswith("e06.pak")
                    and child.key == "blob-000063"
                    and frozenset(owners) == PAIR
                )
                ambiguous += 1
            count += 1
            yield name, a, line, owners
    check((count, ambiguous) == (307, 1))


class MirrorWad(BatchedAgarWadCodec):
    codec_id = "vn_agar_dr1:us-mirrors"
    version = "1.0.0"

    @staticmethod
    def validate_config(cfg):
        check(isinstance(cfg, Mapping) and dict(cfg) == CONFIG)

    def inspect(self, source, config):
        native = super().inspect(source, config)
        shown = visible(native)
        return ArchiveIndex(self.codec_id, shown, Snapshot(native, shown))

    def metadata_summary(self, source, config):
        ix = self.inspect(source, config)
        state = ix.state.native.state
        return dict(
            version=[1, 1],
            extra_header_bytes=0,
            member_count=len(ix.members),
            member_bytes=sum(m.size for m in ix.members),
            directory_count=state.directory_count,
            child_count=state.child_count,
            metadata_bytes=len(state.metadata),
            extension_counts=dict(
                Counter(m.name.rsplit(".", 1)[-1].lower() for m in ix.members)
            ),
            payload_read=False,
            inner_formats_decoded=0,
            offset_base="complete metadata end",
        )

    def native_index(self, index, keys):
        check(
            type(index) is ArchiveIndex
            and index.codec_id == self.codec_id
            and type(index.state) is Snapshot
            and index.members is index.state.visible
        )
        native = index.state.native
        expected = visible(native)
        check(
            len(expected) == len(index.members)
            and all(a is b for a, b in zip(expected, index.members))
        )
        check(type(keys) is tuple and set(keys) <= {m.key for m in expected})
        return native

    def read_members(self, source, index, member_keys, open_output, config):
        return super().read_members(
            source,
            self.native_index(index, member_keys),
            member_keys,
            open_output,
            config,
        )

    def read_member(self, source, index, member_key, output, config):
        return super().read_member(
            source, self.native_index(index, (member_key,)), member_key, output, config
        )

    def rebuild(self, source, index, replacements, output, config):
        check(isinstance(replacements, Mapping) and source is not output)
        native = self.native_index(index, tuple(replacements))
        state = self._checked(source, native, config)
        check(state.source_size == 1306210055)
        digest = sha256()
        for block in self._blocks(source, 0, state.source_size):
            digest.update(block)
        check(digest.hexdigest() == HASH)
        by_body = defaultdict(list)
        members = {m.name: m for m in state.members}
        changes = {}
        pending = dict(replacements)
        codec = Lin()
        for member in state.members:
            if not member.name.endswith(".lin"):
                continue
            self._check()
            stock = self._read(source, member.state.offset, member.size)
            by_body[stock].append(member.name)
            key = member.key
            if key not in pending:
                continue
            supplied = pending[key]
            check(
                supplied is not source
                and supplied is not output
                and _length(supplied) == member.size
            )
            new = self._read(supplied, 0, member.size)
            if new != stock:
                try:
                    doc = codec.parse(stock, LIN)
                    edits = {u.key: u.source for u in codec.parse(new, LIN).units}
                    check(codec.render(doc, edits, LIN) == new)
                except FormatError as exc:
                    raise GameAssetError(
                        "layout", "Invalid mirrored DR1 script edit"
                    ) from exc
                changes[member.name] = new
            pending[key] = BytesIO(new)
        if changes:
            banks = {
                name: self._read(source, members[name].state.offset, members[name].size)
                for name in sorted(BANKS)
            }
            updated = {}
            for name, a, old, owners in routes(banks, by_body):
                desired = {changes.get(owner, old) for owner in owners}
                if len(desired) != 1:
                    raise GameAssetError(
                        "conflict",
                        "The shared slot requires identical translations for e06_000_153.lin and e06_007_153.lin",
                    )
                target = desired.pop()
                if target == old:
                    continue
                if name not in updated:
                    updated[name] = bytearray(banks[name])
                updated[name][a : a + len(old)] = target
            for name, data in updated.items():
                pending[members[name].key] = BytesIO(data)
        return super().rebuild(source, native, pending, output, config)
