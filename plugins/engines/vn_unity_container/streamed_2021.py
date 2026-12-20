# SPDX-License-Identifier: GPL-3.0-only
"""Private exact2021 streamed raw textures; no native inlining conversion."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from types import MappingProxyType
import gc
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame, NativeFile, NativePackageContext
from . import bundle_textures as old_bundle
from .archive import _aliases, _size, _write
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT as PLAIN
from .texture_package import SerializedTexturePackageCodec, VARIANT as PACKAGE
from .texture import RawTextureCodec, Snapshot as ImageSnapshot, View, VARIANT as OLD_IMAGE
from .serialized import VARIANT as SERIALIZED
from .freeze import configuration as cap_config, mapping as cap_mapping
from .proof_facts import schemas, capture_draft, Oversize

ENGINE = '2021.3.15f1'
VARIANT = 'unityfs-2021-raw-one-group-stream64-append-v1'
IMAGE_VARIANT = 'texture2d-2021-raw-private-inline-envelope-v1'
MAX_SOURCE = 16 * 1024**2
MAX_OUTPUT = MAX_SOURCE
MAX_TARGETS = 4096


def fail(code, message): raise GameAssetError(code, message)


def require(ok, code, message):
    if not ok: fail(code, message)


def proxy_dict(value):
    require(type(value) is MappingProxyType, 'snapshot', 'Native lookup requires its canonical mapping proxy')
    refs = gc.get_referents(value)
    require(len(refs) == 1 and type(refs[0]) is dict, 'snapshot', 'Foreign mapping-backed lookups are not native authority')
    return refs[0]


def config(value, image=False):
    if type(value) is MappingProxyType: value = proxy_dict(value)
    require(type(value) is dict and all(type(k) is str for k in value), 'config', 'Exact route configuration uses literal JSON objects')
    try: safe = cap_config(value)
    except (ValueError, TypeError) as error:
        raise GameAssetError('config', 'Exact-route configuration cannot be captured safely') from error
    expected = {'variant', 'unity_version'} if image else {'variant', 'unity_version', 'asset_file', 'resource_file'}
    require(set(safe) == expected and safe['variant'] == (IMAGE_VARIANT if image else VARIANT)
            and safe['unity_version'] == ENGINE, 'config', 'Select the exact2021 streamed-raw route')
    if not image:
        for name in ('asset_file', 'resource_file'):
            require(type(safe[name]) is str, 'config', 'Native node names are literal strings')
            NativeFile(safe[name])
        require(safe['asset_file'].casefold() != safe['resource_file'].casefold(), 'config', 'Asset and resource nodes must differ')
    return safe


@dataclass(frozen=True)
class State:
    bundle_index: ArchiveIndex
    texture_index: ArchiveIndex
    asset_key: str
    resource_key: str
    source_size: int
    source_sha256: bytes


def schema():
    values = schemas(old_bundle)
    values[State] = (14, ('bundle_index', 'texture_index', 'asset_key', 'resource_key', 'source_size', 'source_sha256'))
    values[ImageDocument] = (15, ('codec_id', 'raw', 'frames', 'state', 'api_version'))
    values[ImageFrame] = (16, ('frame_id', 'png', 'width', 'height', 'state'))
    values[ImageSnapshot] = (17, ('unity_version', 'layout', 'views'))
    values[View] = (18, ('level', 'native_offset', 'native_width', 'native_height', 'x', 'y', 'width', 'height'))
    return values


def present(value, shape):
    pending, seen, visits = [value], set(), 0
    while pending:
        current = pending.pop(); visits += 1
        require(visits <= 2_000_000, 'limit', 'Snapshot graph exceeds the explicit work bound')
        kind = type(current)
        if any(kind is primitive for primitive in (type(None), bool, int, str, bytes)): continue
        if id(current) in seen: continue
        seen.add(id(current))
        if kind is tuple:
            require(len(current) <= 100000, 'limit', 'Snapshot tuple exceeds its native limit')
            pending.extend(current); continue
        require(any(kind is native for native in shape), 'snapshot', 'Foreign native snapshot field')
        names = shape[kind][1]
        try: fields = object.__getattribute__(current, '__dict__')
        except AttributeError: fail('snapshot', 'Native dataclass lacks its complete instance fields')
        expected = set(names) | ({'_members_by_key'} if kind is ArchiveIndex else set())
        require(type(fields) is dict and all(type(k) is str for k in fields) and set(fields) == expected,
                'snapshot', 'Missing or extra native snapshot field')
        copied = fields.copy()
        pending.extend(copied[name] for name in names)
        if kind is ArchiveIndex:
            lookup = proxy_dict(copied['_members_by_key'])
            members = copied['members']
            require(type(members) is tuple and len(lookup) == len(members), 'snapshot', 'Native lookup coverage differs')
            require(all(type(key) is str for key in lookup), 'snapshot', 'Native lookup keys must be exact strings')
            for member in members:
                require(type(member) is ArchiveMember, 'snapshot', 'Foreign member in native lookup')
                key = object.__getattribute__(member, 'key')
                require(type(key) is str and lookup.get(key) is member, 'snapshot', 'Native lookup identity differs')


def captured(value):
    shape = schema()
    wrapper = value if type(value) is ArchiveIndex else ArchiveIndex('vn_unity_container:private-proof', (), value)
    try:
        present(wrapper, shape)
        draft, private = capture_draft(wrapper, shape)
        proof = draft.finish()  # callback-free hashes of privately captured immutable fields
    except Oversize:
        fail('limit', 'Exact-route snapshot exceeds its explicit proof budget')
    except (AttributeError, TypeError, KeyError, ValueError, OverflowError, OSError) as error:
        raise GameAssetError('snapshot', 'Native fields cannot be captured safely') from error
    return proof, private if type(value) is ArchiveIndex else private.state


def targets(value, maximum):
    try: return cap_mapping(value, maximum)
    except (ValueError, TypeError) as error:
        raise GameAssetError('mapping', 'Exact-route replacement mapping cannot be captured safely') from error


class Streamed2021ImageCodec(RawTextureCodec):
    codec_id = 'vn_unity_container:texture2d-2021-raw-stream-envelope'
    version = '1.0.0'

    @staticmethod
    def validate_config(value): config(value, True)

    def encode(self, document, replacements, incoming_config):
        before, private = captured(document)
        safe = config(incoming_config, True)
        selected = targets(replacements, 512)
        require(captured(document)[0] == before, 'snapshot', 'Image snapshot changed during input capture')
        result = super().encode(private, selected, safe)
        require(config(incoming_config, True) == safe and captured(document)[0] == before,
                'snapshot', 'Image snapshot/configuration changed during encoding')
        return result


class FullWitnessPackage(SerializedTexturePackageCodec):
    def witness(self, source):
        size = _size(source)
        require(size <= MAX_SOURCE, 'limit', 'Exact resource exceeds16MiB')
        value = sha256()
        for block in self.serialized.blocks(source, 0, size): value.update(block)
        require(_size(source) == size, 'conflict', 'Resource size changed during capture')
        return size, value.digest()


class Streamed2021BundleCodec:
    api_version, version, can_write = 1, '1.0.0', True
    codec_id = 'vn_unity_container:bundle-2021-raw-stream64'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self.bundle = PlainUnityFSArchiveCodec(cancellation)
        self.package = FullWitnessPackage(cancellation)

    def check(self):
        if self.cancellation is not None: self.cancellation.check()

    @staticmethod
    def validate_config(value): config(value)

    def freeze(self, source, limit=MAX_SOURCE):
        size = _size(source)
        require(0 <= size <= limit, 'limit', 'Exact streamed input exceeds its small-source bound')
        parts = []
        for offset in range(0, size, 65536):
            self.check(); source.seek(offset); body = source.read(min(65536, size-offset))
            require(type(body) is bytes and len(body) == min(65536, size-offset), 'stream', 'Exact native input is truncated')
            parts.append(body)
        data = b''.join(parts)
        for offset in range(0, size, 65536):
            self.check(); source.seek(offset); body = source.read(min(65536, size-offset))
            require(type(body) is bytes and body == data[offset:offset+len(body)] and len(body) == min(65536, size-offset),
                    'conflict', 'Exact native source changed during complete capture')
        require(_size(source) == size, 'conflict', 'Exact native source changed size')
        return data

    def inputs(self, data, safe):
        private_source = BytesIO(data)
        outer = self.bundle.inspect(private_source, {'variant': PLAIN})
        require(outer.state.expanded <= MAX_SOURCE, 'limit', 'Exact native expanded bundle exceeds16MiB')
        selected = {member.name: member for member in outer.members}
        require(safe['asset_file'] in selected and safe['resource_file'] in selected, 'sources', 'Exact native nodes are absent')
        asset, resource = selected[safe['asset_file']], selected[safe['resource_file']]
        require(asset.state.flags == 4 and resource.state.flags == 0 and asset.size <= MAX_SOURCE and resource.size <= MAX_SOURCE,
                'variant', 'Exact native node flags/sizes differ')
        reader = old_bundle.RangeReader(private_source, self.bundle, outer)
        streams = {member.name: old_bundle.NodeStream(reader, member.state) for member in (asset, resource)}
        aliases = {f'archive:/{asset.name}/{resource.name}': resource.name, f'archive:/{resource.name}': resource.name}
        params = {'variant': PACKAGE, 'unity_version': ENGINE, 'asset_file': asset.name,
                  'resource_files': [resource.name], 'resource_aliases': aliases}
        return outer, asset, resource, streams, params

    def canonical(self, data, safe):
        outer, asset, resource, streams, params = self.inputs(data, safe)
        native = self.package.inspect(streams, params, context=NativePackageContext('und', 'und'))
        require(native.state.asset_index.state.format == 22, 'variant', 'Exact2021 route requires SerializedFile22')
        members, aggregate = [], 0
        for member in native.members:
            state = member.state; layout = state.layout
            if not layout.stream_path: continue
            record = native.state.asset_index.member(state.object_key)
            # Only this observed native streamed form, never an inline tail guess.
            if record.size != layout.metadata_end or state.tail or state.pixel_file != resource.name: continue
            original = self.package.serialized.read(streams[asset.name], native.state.asset_index.state.data_offset
                                                     + record.state.relative_offset, record.size)
            require(original[:layout.pixel_offset] == layout.prefix
                    and struct.unpack_from('<QI', original, layout.pixel_offset) == (layout.stream_offset, layout.byte_count),
                    'metadata', 'Native uint64 StreamingInfo differs from its exact layout')
            # Aliased native ranges can multiply projected bytes even when the
            # complete compressed/expanded source remains small. Bound the
            # aggregate BEFORE projecting or retaining any pixel envelope.
            aggregate += member.size
            require(len(members) < MAX_TARGETS and aggregate <= MAX_SOURCE,
                    'limit', 'Exact route admitted count/aggregate envelopes exceed their independent limits')
            members.append(ArchiveMember(asset.key + '-' + member.key, asset.key + '/' + member.name, member.size, state))
        return ArchiveIndex(self.codec_id, tuple(members), State(outer, native, asset.key, resource.key, len(data), sha256(data).digest()))

    def final(self, source, data, index, proof, incoming_config, safe):
        require(self.freeze(source) == data, 'conflict', 'Native input changed during callbacks')
        self.check()
        require(config(incoming_config) == safe and captured(index)[0] == proof,
                'conflict', 'Native snapshot/configuration changed during callbacks')

    def inspect(self, source, incoming_config):
        safe = config(incoming_config)
        data = self.freeze(source)
        fresh = self.canonical(data, safe)
        require(self.freeze(source) == data, 'conflict', 'Native source changed during inspection')
        self.check(); require(config(incoming_config) == safe, 'config', 'Native configuration changed during inspection')
        return fresh

    def checked(self, source, index, incoming_config):
        proof, private = captured(index)
        safe = config(incoming_config)
        require(captured(index)[0] == proof, 'conflict', 'Native snapshot changed during configuration capture')
        data = self.freeze(source)
        fresh = self.canonical(data, safe)
        require(captured(fresh)[0] == proof, 'conflict', 'Native snapshot differs from complete fresh source facts')
        self.final(source, data, index, proof, incoming_config, safe)
        return data, fresh, safe, proof

    def projected(self, data, index, member, safe):
        _, asset, resource, streams, params = self.inputs(data, safe)
        output = BytesIO()
        self.package.project(streams, index.state.texture_index.member(member.state.object_key), output)
        require(len(output.getvalue()) == member.size, 'contract', 'Private image envelope differs from declared size')
        return output.getvalue()

    def read_member(self, source, index, key, output, incoming_config):
        initial, _private = captured(index)
        require(type(key) is str, 'unknown_member', 'Native member keys are literal strings')
        require(not _aliases(source, output) and _size(output) == 0, 'stream', 'Image envelope output must be separate and empty')
        data, fresh, safe, proof = self.checked(source, index, incoming_config)
        require(proof == initial, 'snapshot', 'Native snapshot changed during output preflight')
        member = fresh.member(key)
        body = self.projected(data, fresh, member, safe)
        for position in range(0, len(body), 65536):
            self.check(); output.seek(position); _write(output, body[position:position+65536])
        self.final(source, data, index, proof, incoming_config, safe)

    def rebuild(self, source, index, replacements, output, incoming_config):
        initial, _private = captured(index)
        safe = config(incoming_config)
        selected = targets(replacements, MAX_TARGETS)
        require(captured(index)[0] == initial, 'conflict', 'Native snapshot changed during replacement capture')
        require(not _aliases(source, output) and _size(output) == 0, 'stream', 'Native output must be separate and empty')
        require(all(not _aliases(incoming, source) and not _aliases(incoming, output) for incoming in selected.values()),
                'stream', 'Native replacement streams must be separate')
        data, fresh, safe, proof = self.checked(source, index, safe)
        require(proof == initial, 'conflict', 'Native snapshot changed before planning')
        require(type(selected) is dict and all(type(key) is str for key in selected), 'mapping', 'Native replacements use literal keys')
        for key in selected: fresh.member(key)
        _, asset, resource, streams, params = self.inputs(data, safe)
        native_index = fresh.state.texture_index
        asset_raw = self.freeze(streams[asset.name]); resource_raw = self.freeze(streams[resource.name])
        appended, changes, expected = bytearray(resource_raw), {}, {}
        frozen_targets, amount = {}, 0
        for key, incoming in selected.items():
            body = self.freeze(incoming, MAX_SOURCE + 73728); amount += len(body)
            require(amount <= MAX_SOURCE, 'limit', 'Replacement batch exceeds16MiB')
            frozen_targets[key] = body
        for member in fresh.members:
            baseline = self.projected(data, fresh, member, safe)
            target = frozen_targets.get(member.key, baseline)
            entry = member.state
            require(len(target) == member.size and target.startswith(entry.prefix) and target[len(entry.prefix)+entry.layout.byte_count:] == b'',
                    'metadata', 'Private envelope metadata/size differs')
            expected[member.key] = target
            if target == baseline: continue
            pixels = target[len(entry.prefix):]
            require(len(pixels) == entry.layout.byte_count, 'geometry', 'Private mip payload differs')
            offset = (len(appended) + 15) & ~15
            require(offset + len(pixels) <= MAX_SOURCE, 'limit', 'Appended resource exceeds16MiB')
            appended.extend(bytes(offset-len(appended))); appended.extend(pixels)
            original = native_index.state.asset_index.member(entry.object_key)
            begin = native_index.state.asset_index.state.data_offset + original.state.relative_offset
            native = bytearray(asset_raw[begin:begin+original.size])
            require(len(native) == original.size and native[:entry.layout.pixel_offset] == entry.layout.prefix
                    and struct.unpack_from('<QI', native, entry.layout.pixel_offset) == (entry.layout.stream_offset, entry.layout.byte_count),
                    'metadata', 'Original native uint64 descriptor differs')
            struct.pack_into('<Q', native, entry.layout.pixel_offset, offset)
            changes[entry.object_key] = BytesIO(bytes(native))
        if changes:
            changed_asset = BytesIO()
            self.package.serialized.rebuild(BytesIO(asset_raw), native_index.state.asset_index, changes, changed_asset,
                                           {'variant': SERIALIZED, 'unity_version': ENGINE})
            asset_out = changed_asset.getvalue()
            require(len(asset_out) <= MAX_SOURCE, 'limit', 'Appended asset exceeds16MiB')
            candidate = BytesIO()
            self.bundle.rebuild(BytesIO(data), fresh.state.bundle_index,
                {asset.key: BytesIO(asset_out), resource.key: BytesIO(bytes(appended))}, candidate, {'variant': PLAIN})
            built = candidate.getvalue()
            require(len(built) <= MAX_OUTPUT, 'limit', 'Changed bundle exceeds its readable16MiB limit')
            self.verify_plan(data, built, fresh, safe, changes, expected, asset_raw, resource_raw)
        else:
            built = data
        self.final(source, data, index, proof, incoming_config, safe)
        for position in range(0, len(built), 65536):
            self.check(); output.seek(position); _write(output, built[position:position+65536])
        self.final(source, data, index, proof, incoming_config, safe)

    def verify_plan(self, before, after, original, safe, changes, expected, asset_raw, resource_raw):
        fresh = self.canonical(after, safe)
        require([(x.key, x.name, x.size) for x in fresh.members] == [(x.key, x.name, x.size) for x in original.members],
                'metadata', 'Changed native member set differs')
        outer_old, _, _, old_streams, _ = self.inputs(before, safe)
        outer_new, asset, resource, streams, _ = self.inputs(after, safe)
        require([(x.key, x.name, x.state.flags) for x in outer_new.members] == [(x.key, x.name, x.state.flags) for x in outer_old.members],
                'metadata', 'Native outer node identity differs')
        old_blocks, new_blocks = outer_old.state.blocks, outer_new.state.blocks
        require(len(new_blocks) >= len(old_blocks)
                and [(b.virtual, b.expanded, b.stored, b.flags) for b in new_blocks[:len(old_blocks)]]
                == [(b.virtual, b.expanded, b.stored, b.flags) for b in old_blocks],
                'preservation', 'Original encoded native block descriptors changed')
        prior_storage = before[outer_old.state.data_start:outer_old.state.data_end]
        require(after[outer_new.state.data_start:outer_new.state.data_start+len(prior_storage)] == prior_storage,
                'preservation', 'Complete original encoded native storage changed')
        # Complete genuine public native member reads, including every opaque node.
        for old in outer_old.members:
            sink_old, sink_new = BytesIO(), BytesIO()
            self.bundle.read_member(BytesIO(before), outer_old, old.key, sink_old, {'variant': PLAIN})
            self.bundle.read_member(BytesIO(after), outer_new, old.key, sink_new, {'variant': PLAIN})
            if old.key not in {asset.key, resource.key}:
                require(sink_old.getvalue() == sink_new.getvalue(), 'preservation', 'Opaque native node changed')
        native_new = self.freeze(streams[asset.name]); pixels_new = self.freeze(streams[resource.name])
        require(pixels_new.startswith(resource_raw), 'preservation', 'Original resource prefix changed')
        old_index, new_index = original.state.texture_index.state.asset_index, fresh.state.texture_index.state.asset_index
        require(new_index.state.data_offset == old_index.state.data_offset
                and native_new[old_index.state.data_offset:len(asset_raw)] == asset_raw[old_index.state.data_offset:],
                'preservation', 'Original SerializedFile body bytes changed')
        prefix = bytearray(native_new[:old_index.state.data_offset])
        for member in old_index.members:
            revised = new_index.member(member.key)
            require((member.key, member.name, member.size, member.state.class_id, member.state.path_id) ==
                    (revised.key, revised.name, revised.size, revised.state.class_id, revised.state.path_id),
                    'preservation', 'Native object identity/size changed')
            if member.key in changes:
                prefix[member.state.offset_field:member.state.offset_field+8] = old_index.state.prefix[member.state.offset_field:member.state.offset_field+8]
            else:
                require(revised.state.relative_offset == member.state.relative_offset, 'preservation', 'Unselected native record moved')
        prefix[24:32] = old_index.state.prefix[24:32]
        require(bytes(prefix) == old_index.state.prefix, 'preservation', 'Opaque SerializedFile metadata changed')
        for member in fresh.members:
            require(self.projected(after, fresh, member, safe) == expected[member.key], 'preservation', 'Selected/unselected mip payload differs')
