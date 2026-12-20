"""WILL English story bundle with original, read-only native actor tables.

Speaker identifiers are explicit native role codes, not inferred human names.
SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, FormatError, NativePackageContext
from .archive import _aliases, _size, _write
from .bundle_textures import RangeReader, NodeStream
from .extended_bundle import PlainUnityFSArchiveCodec
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .simple_textasset import decode
from .will_archive import WillArchive, UNITY, VARIANT as ARCHIVE
from .will_po import PROJECTION, ROLE, KEY, MAX_BODY, WillPo, VARIANT as PO, split
from .snapshot import same
from .freeze import configuration, mapping

VARIANT = 'will-english-story-native-roles-v1'
PREFIX = 'WILL_Data/StreamingAssets/AssetBundles/'
FILES = {PREFIX + 'localization.bundle.eng-latn-us': 174,
         PREFIX + 'data.bundle': 420, PREFIX + 'leveldata-retail.bundle': 237}
PRIMARY = PREFIX + 'localization.bundle.eng-latn-us'


def fail(code, message):
    raise GameAssetError(code, message)


def po_call(method, *args):
    try:
        return getattr(WillPo(), method)(*args)
    except FormatError as error:
        raise GameAssetError('localization', 'Invalid bounded WILL native localization data') from error


@dataclass(frozen=True)
class Snapshot:
    native: ArchiveIndex
    envelope: bytes
    facts: tuple


class WillStoryPackage:
    api_version = 2
    codec_id = 'vn_unity_container:will-story-native-roles'
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.archive = WillArchive(cancellation)
        self.cancellation = cancellation

    def validate_config(self, config):
        if dict(configuration(config)) != {'variant': VARIANT}:
            fail('config', 'Select the exact WILL English story and actor-table package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail('context', 'WILL requires host language context')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        sources = mapping(sources, 3)
        if set(sources) != set(FILES):
            fail('sources', 'WILL requires the exact three native story-table bundles')
        values = tuple(sources.values())
        if any(_aliases(a, b) for i, a in enumerate(values) for b in values[i+1:]):
            fail('stream', 'WILL native sources must be independent')
        return sources

    def facts(self, sources):
        result = []
        for name, source in sorted(sources.items()):
            size = _size(source)
            if not 40 <= size <= 64 * 1024**2:
                fail('limit', 'WILL story source exceeds its byte budget')
            digest = sha256()
            for position in range(0, size, 65536):
                if self.cancellation is not None:
                    self.cancellation.check()
                source.seek(position)
                block = source.read(min(65536, size-position))
                if type(block) is not bytes or len(block) != min(65536, size-position):
                    fail('stream', 'WILL story source changed during bounded hashing')
                digest.update(block)
            if _size(source) != size:
                fail('conflict', 'WILL story source size changed during hashing')
            result.append((name, size, digest.digest()))
        return tuple(result)

    def tables(self, source, offset):
        from .offset_archive import BoundedSlice
        source.seek(0)
        prefix = source.read(offset + 8)
        if prefix[-8:] != b'UnityFS\0':
            fail('variant', 'WILL native actor-table offset changed')
        # The generic bounded outer wrapper validates exact prefix/EOF closure
        # for editable archives. Read-only actor tables require the same closure.
        inner = BoundedSlice(source, offset, _size(source) - offset)
        bundle = PlainUnityFSArchiveCodec()
        outer = bundle.inspect(inner, {'variant': bundle.variant})
        serialized = SerializedArchiveCodec()
        tables = {}
        for member in outer.members:
            if member.state.flags != 4:
                continue
            native = NodeStream(RangeReader(inner, bundle, outer), member.state)
            index = serialized.inspect(native, {'variant': SERIALIZED, 'unity_version': UNITY})
            for item in index.members:
                if item.state.class_id != 49:
                    continue
                position = index.state.data_offset + item.state.relative_offset
                body = serialized.read(native, position, item.size)
                text = decode(body, max_script=MAX_BODY)
                length = int.from_bytes(text.prefix[:4], 'little')
                name = text.prefix[4:4+length].decode('utf8')
                if name in tables:
                    fail('metadata', 'Duplicate WILL native actor table')
                try:
                    tables[name] = json.loads(text.text)
                except (ValueError, RecursionError) as error:
                    raise GameAssetError('metadata', 'Invalid WILL native actor table JSON') from error
        return tables

    def inspect(self, sources, config, *, context):
        sources = self.inputs(sources, config, context)
        facts = self.facts(sources)
        native = self.archive.inspect(sources[PRIMARY], {'variant': ARCHIVE, 'offset': FILES[PRIMARY]})
        if len(native.members) != 1 or not native.members[0].name.endswith('.textasset'):
            fail('variant', 'WILL English localization bundle must contain its one native PO table')
        projected = BytesIO()
        self.archive.read_member(sources[PRIMARY], native, native.members[0].key, projected,
                                 {'variant': ARCHIVE, 'offset': FILES[PRIMARY]})
        document = po_call('parse', projected.getvalue(), {'variant': PO})
        known = {unit.key for unit in document.units}
        roles = {}
        variants = {}
        for key in known:
            variants.setdefault(key.split('/', 1)[0], []).append(key)
        data = self.tables(sources[PREFIX+'data.bundle'], FILES[PREFIX+'data.bundle'])
        levels = self.tables(sources[PREFIX+'leveldata-retail.bundle'], FILES[PREFIX+'leveldata-retail.bundle'])

        def put(identifier, role):
            key = 'STRINGS.DIALOG.CONTENT.' + identifier
            if type(role) is not str or not ROLE.fullmatch(role) or type(identifier) is not str or not KEY.fullmatch(key):
                fail('metadata', 'Invalid WILL native speaker identifier')
            for variant in variants.get(key, ()):
                if variant in known:
                    if variant in roles and roles[variant] != role:
                        fail('metadata', 'Conflicting WILL native speaker ownership')
                    roles[variant] = role

        for identifier, row in data['DIALOG']['CONTENT'].items():
            if row.get('PARAM1') == 'default':
                put(identifier, row['PARAM2'])
        for name, level in levels.items():
            if not name.isdigit():
                continue
            for sentence in level['SENTENCE'].values():
                identifier = sentence.get('CONTENT_ID')
                if type(identifier) is not str or not identifier.startswith(name+'_'):
                    fail('metadata', 'WILL letter context differs from its native level identifier')
                side = sentence['ID'][:1]
                role = level.get(side+'NAMECODE')
                if role is not None:
                    put(identifier, role)
        metadata = json.dumps(roles, sort_keys=True, separators=(',', ':')).encode('ascii')
        envelope = PROJECTION + len(metadata).to_bytes(4, 'little') + metadata
        member = native.members[0]
        exposed = ArchiveMember(member.key, member.name, member.size+len(envelope), None)
        if facts != self.facts(sources):
            fail('conflict', 'WILL native sources changed during actor linkage')
        return ArchiveIndex(self.codec_id, (exposed,), Snapshot(native, envelope, facts))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail('conflict', 'WILL linked story snapshot changed')
        return fresh

    def read_member(self, sources, index, key, output, config, *, context):
        sources = self.inputs(sources, config, context)
        fresh = self.checked(sources, index, config, context)
        fresh.member(key)
        if any(_aliases(source, output) for source in sources.values()):
            fail('stream', 'WILL projected output aliases a native source')
        _write(output, fresh.state.envelope)
        self.archive.read_member(sources[PRIMARY], fresh.state.native, key, output,
                                 {'variant': ARCHIVE, 'offset': FILES[PRIMARY]})
        if self.facts(sources) != fresh.state.facts:
            fail('conflict', 'WILL actor source changed during projected output')

    def read_members(self, sources, index, keys, open_output, config, *, context):
        if (type(keys) is not tuple or len(keys) > 1 or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('key', 'Invalid WILL story batch')
        for key in keys:
            with open_output(key) as output:
                self.read_member(sources, index, key, output, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        sources = self.inputs(sources, config, context)
        fresh = self.checked(sources, index, config, context)
        replacements, outputs = mapping(replacements, 1), mapping(outputs, 3)
        if set(outputs) != set(sources):
            fail('sources', 'WILL outputs must match all original native files')
        sinks = tuple(outputs.values())
        if (any(_size(sink) for sink in sinks)
                or any(_aliases(a, b) for i, a in enumerate(sinks) for b in sinks[i+1:])
                or any(_aliases(a, b) for a in sources.values() for b in sinks)):
            fail('stream', 'WILL rebuild needs empty independent output streams')
        changes = {}
        for key, stream in replacements.items():
            fresh.member(key)
            if any(_aliases(stream, other) for other in (*sinks, *sources.values())):
                fail('stream', 'WILL target aliases a physical native stream')
            if not 8 <= _size(stream) <= 5 * 1024**2:
                fail('limit', 'WILL projected replacement exceeds its byte budget')
            stream.seek(0)
            raw = stream.read()
            try:
                envelope, body, _ = split(raw)
            except FormatError as error:
                raise GameAssetError('metadata', 'Invalid WILL native speaker projection') from error
            if envelope != fresh.state.envelope:
                fail('metadata', 'WILL native speaker metadata changed')
            original = BytesIO()
            self.archive.read_member(sources[PRIMARY], fresh.state.native, key, original,
                                     {'variant': ARCHIVE, 'offset': FILES[PRIMARY]})
            baseline = po_call('parse', original.getvalue(), {'variant': PO})
            candidate = po_call('parse', body, {'variant': PO})
            if [u.key for u in baseline.units] != [u.key for u in candidate.units]:
                fail('metadata', 'WILL localization context identities changed')
            expected = po_call('render', baseline, {u.key: u.source for u in candidate.units}, {'variant': PO})
            if body != expected:
                fail('metadata', 'WILL replacement changed opaque original localization data')
            changes[key] = BytesIO(body)
        self.archive.rebuild(sources[PRIMARY], fresh.state.native, changes, outputs[PRIMARY],
                             {'variant': ARCHIVE, 'offset': FILES[PRIMARY]})
        for name in set(sources)-{PRIMARY}:
            size = _size(sources[name])
            for position in range(0, size, 65536):
                sources[name].seek(position)
                block = sources[name].read(min(65536,size-position))
                if type(block) is not bytes or len(block) != min(65536,size-position):
                    fail('stream', 'WILL actor table changed during bounded copying')
                _write(outputs[name], block)
        if self.facts(sources) != fresh.state.facts:
            fail('conflict', 'WILL original story source changed during rebuild')
