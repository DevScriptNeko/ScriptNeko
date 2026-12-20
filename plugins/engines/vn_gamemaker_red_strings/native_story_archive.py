# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed native STRG story literal and all eleven same-file texture atlases."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from types import MappingProxyType
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from ._native_txtr.growing_archive import GrowingArchive8, VARIANT as ATLAS
from ._native_txtr.strg_growth import strings, rebuild as rebuild_strings, MAX_LITERAL
from ._native_txtr.prefix_archive import _empty_output, _separate, _size, _write, _closed_output, CHUNK
from .native_safety import configuration, mapping, same
from .preformat_literals import PreformatLiterals, VARIANT as TEXT

ID = 'vn_gamemaker_red_strings:native-story-and-atlas-growth'
VARIANT = 'red-strings-reviewed-strg2588-txtr8-native-growth-v1'
SELECTED = (2588,)


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    size: int
    digest: str
    members: tuple


class NativeStoryAndAtlasArchive:
    api_version, version, can_write, batch_read_api_version = 1, '1.0.0', True, 1
    codec_id = ID

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self.leaf = GrowingArchive8(check=self.check)

    def check(self):
        if self.cancellation is not None:
            self.cancellation() if callable(self.cancellation) else self.cancellation.check()

    @staticmethod
    def config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unstable native story archive configuration') from error
        if value != {'variant': VARIANT}:
            fail('config', 'Select the reviewed native STRG2588 and TXTR8 variant')
        return value

    def validate_config(self, config):
        self.config(config)

    def material(self, private, size, digest):
        child = self.leaf._parse(private, size, digest)
        private.seek(0); parts = []
        for at in range(0, size, CHUNK):
            self.check(); part = private.read(min(CHUNK, size - at))
            if type(part) is not bytes or len(part) != min(CHUNK, size - at):
                fail('stream', 'Native story archive capture was truncated')
            parts.append(part)
        raw = b''.join(parts); native = strings(raw, child)
        if any(i >= len(native) for i in SELECTED):
            fail('variant', 'Reviewed native story string identity is missing')
        views = {m.key: (m.name, raw[m.state.start:m.state.start + m.size]) for m in child.members}
        for identity in SELECTED:
            value = native[identity][1]
            PreformatLiterals().parse(value, {'variant': TEXT})
            views['string-' + str(identity)] = (f'native-strings/{identity:05d}.ute', value)
        members = tuple(ArchiveMember(key, name, len(value)) for key, (name, value) in views.items())
        state = Snapshot(size, digest, tuple((key, name, len(value), sha256(value).hexdigest()) for key, (name, value) in views.items()))
        return raw, child, views, ArchiveIndex(ID, members, state)

    @staticmethod
    def same_index(index, baseline):
        if (not same(index, baseline) or type(index._members_by_key) is not MappingProxyType
                or set(index._members_by_key) != {m.key for m in baseline.members}
                or any(index._members_by_key[m.key] is not m for m in index.members)):
            fail('snapshot', 'Native story archive snapshot changed')

    def inspect(self, source, config):
        selected = self.config(config)
        with self.leaf._snapshot(source) as (private, size, digest):
            _, _, _, index = self.material(private, size, digest)
            if self.config(config) != selected:
                fail('config', 'Native story archive configuration changed')
            return index

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def opening(_):
            yield output
        self.read_members(source, index, (key,), opening, config)

    def read_members(self, source, index, keys, open_output, config):
        selected = self.config(config)
        if type(index) is not ArchiveIndex or type(index.state) is not Snapshot:
            fail('snapshot', 'Expected the original native story archive index')
        with self.leaf._snapshot(source, (index.state.size, index.state.digest)) as (private, size, digest):
            _, _, views, fresh = self.material(private, size, digest); self.same_index(index, fresh)
            if (type(keys) is not tuple or any(type(k) is not str or k not in views for k in keys)
                    or len(set(keys)) != len(keys) or not callable(open_output)):
                fail('contract', 'Expected unique ordered native story/atlas member keys')
            for key in keys:
                with open_output(key) as output:
                    _empty_output(source, output); data = views[key][1]
                    for at in range(0, len(data), CHUNK):
                        self.check(); _write(output, data[at:at + CHUNK])
                    _closed_output(output, len(data))
            self.same_index(index, fresh)
            if self.config(config) != selected:
                fail('config', 'Native story archive configuration changed during batch callbacks')

    def rebuild(self, source, index, replacements, output, config):
        selected = self.config(config); _empty_output(source, output)
        if type(index) is not ArchiveIndex or type(index.state) is not Snapshot:
            fail('snapshot', 'Expected the original native story archive index')
        with self.leaf._snapshot(source, (index.state.size, index.state.digest)) as (private, size, digest):
            raw, child, views, fresh = self.material(private, size, digest); self.same_index(index, fresh)
            try:
                targets = mapping(replacements, len(views))
            except ValueError as error:
                raise GameAssetError('mapping', 'Unstable native story replacements') from error
            if set(targets) - set(views):
                fail('member', 'Unknown native story/atlas replacement')
            captured = {}; story = {}
            for key, stream in targets.items():
                _separate(source, stream); _separate(output, stream)
                length = _size(stream)
                if key.startswith('texture-'):
                    captured[key] = BytesIO(self.leaf._target(stream, length))
                else:
                    if not 1 <= length <= MAX_LITERAL:
                        fail('limit', 'Native story literal replacement exceeds1MiB')
                    stream.seek(0); pieces = []
                    for at in range(0, length, CHUNK):
                        self.check(); data = stream.read(min(CHUNK, length - at))
                        if type(data) is not bytes or len(data) != min(CHUNK, length - at):
                            fail('stream', 'Native story replacement was truncated')
                        pieces.append(data)
                    value = b''.join(pieces)
                    if stream.read(1) != b'' or _size(stream) != length:
                        fail('stream', 'Native story replacement extent changed')
                    codec = PreformatLiterals(); before = codec.parse(views[key][1], {'variant': TEXT}); after = codec.parse(value, {'variant': TEXT})
                    if tuple(u.key for u in before.units) != tuple(u.key for u in after.units):
                        fail('literal', 'Native story literal identities changed')
                    if codec.render(before, {u.key: u.source for u in after.units}, {'variant': TEXT}) != value:
                        fail('metadata', 'Native story replacement changed instructions')
                    story[int(key.removeprefix('string-'))] = value
            # Both operations retain stable native identities. The first may
            # append PNGs; the second rebases their final absolute pointers.
            intermediate = BytesIO(); self.leaf.rebuild(BytesIO(raw), child, captured, intermediate, {'variant': ATLAS})
            result = rebuild_strings(intermediate.getvalue(), story, selected_ids=SELECTED, cancellation=self.check)
            self.same_index(index, fresh)
            if self.config(config) != selected:
                fail('config', 'Native story archive configuration changed before publication')
            for at in range(0, len(result), CHUNK):
                self.check(); _write(output, result[at:at + CHUNK])
            _closed_output(output, len(result)); self.same_index(index, fresh)
            if self.config(config) != selected:
                fail('config', 'Native story archive configuration changed during publication callbacks')
