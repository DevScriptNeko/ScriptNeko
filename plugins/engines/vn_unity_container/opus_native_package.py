# SPDX-License-Identifier: GPL-3.0-only
"""OPUS native graphics and localization sharing one physical source graph.

Graphics append first into a private primary-asset spool. Selected text objects
then append to that same file, retaining every image and unrelated object. Other
native outputs use the existing checked graph writer directly.
"""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from json import dumps
from struct import pack, unpack_from
import tempfile
from scriptneko.sdk import ArchiveIndex, ArchiveMember, NativePackageContext, GameAssetError
from .opus_graphics_package import OpusGraphicsPackage, VARIANT as GRAPHICS
from .opus_private_serialized import UNITY
from .opus_actor_links import collect
from .opus_story import PROJECTION, split_projection
from .opus_localization import OpusLocalizationEnglish, TABLES, VARIANT as LOCALIZATION
from .simple_textasset import decode
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .somnium2_rgba_package import frozen_config, frozen_mapping, identity, CheckedOutput, Borrowed
from .archive import _size, _aliases, _write
from .snapshot import same

VARIANT = 'opus-reviewed-complete-native-localization-v1'
CONFIG = {'variant': GRAPHICS}
SERIAL = {'variant': SERIALIZED, 'unity_version': UNITY}


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class TextBinding:
    table: str
    object_key: str
    offset: int
    size: int
    native_sha256: bytes
    envelope: bytes


@dataclass(frozen=True)
class Binding:
    kind: str
    key: str


@dataclass(frozen=True)
class Snapshot:
    graphics: ArchiveIndex
    texts: tuple


def template(raw, table):
    """Unselected JSON/native bytes and each protected decoded literal template."""
    codec = OpusLocalizationEnglish()
    doc = codec.parse(raw, {'variant': LOCALIZATION, 'table': table})
    envelope, body, _ = split_projection(raw)
    native = decode(body, max_script=4 * 1024**2)
    masked = native.text
    for field in reversed(doc.state.fields):
        parts, position = [], 0
        for a, b in field.parts:
            parts.extend((field.value[position:a], None))
            position = b
        parts.append(field.value[position:])
        masked = masked[:field.start] + dumps(parts, ensure_ascii=False) + masked[field.end:]
    return envelope, native.prefix, native.bom, masked


class OpusNativePackage:
    api_version, version, can_write, batch_read_api_version = 2, '1.0.0', True, 1
    codec_id = 'vn_unity_container:opus-complete-native-localization'

    def __init__(self, cancellation=None):
        self.graphics = OpusGraphicsPackage(cancellation)
        self.serialized = SerializedArchiveCodec(cancellation)
        self.required = self.graphics.required
        self.primary = self.graphics.primary_text_file

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config)) != {'variant': VARIANT}:
            fail('config', 'Select the reviewed complete OPUS native localization group')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            fail('context', 'This exact native recipe selects English source columns')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        self.graphics.inputs(sources, CONFIG, context)

    def full_scene_indices(self, graphics):
        result = {}
        wanted = set(self.graphics.scene_files)
        for group, child in zip(self.graphics.groups, graphics.state.children, strict=True):
            name = group['name']
            if name not in wanted:
                continue
            if group['kind'] != 'physical':
                fail('config', 'Reviewed OPUS actor sources must be loose scene assets')
            native = child.state.asset_index
            # All actor sources retain fewer than100k physical objects. The
            # large155k record CAB remains image-only in its private helper.
            records = native.state.records
            if len(records) > 100000:
                fail('limit', 'Reviewed actor source exceeds the separate public metadata bound')
            members = tuple(ArchiveMember(f'object-{record.ordinal:06d}', self.serialized.name(record), record.size, record)
                            for record in records)
            result[name] = ArchiveIndex(self.serialized.codec_id, members, native.state)
        if set(result) != wanted or self.primary not in result:
            fail('config', 'Complete reviewed OPUS actor-scene closure required')
        return result

    def texts(self, sources, graphics):
        scenes = self.full_scene_indices(graphics)
        primary = scenes[self.primary]
        actors = collect(self.serialized, sources[self.primary], primary,
                         [(sources[n], scenes[n]) for n in self.graphics.scene_files if n != self.primary])
        payload = dumps(actors, sort_keys=True, separators=(',', ':')).encode('utf8')
        envelope = PROJECTION + pack('<I', len(payload)) + payload
        bindings = []
        for member in primary.members:
            if member.state.class_id != 49 or not 8 <= member.size <= 4 * 1024**2 + 4104:
                continue
            at = primary.state.data_offset + member.state.relative_offset
            prefix = self.serialized.read(sources[self.primary], at, min(256, member.size))
            count = unpack_from('<I', prefix)[0]
            if not 1 <= count <= min(128, len(prefix) - 4):
                continue
            try:
                name = prefix[4:4 + count].decode('utf8')
            except UnicodeError:
                continue
            if name not in TABLES:
                continue
            raw = self.serialized.read(sources[self.primary], at, member.size)
            selected = envelope if name == 'StoryLocalization' else b''
            OpusLocalizationEnglish().parse(selected + raw, {'variant': LOCALIZATION, 'table': name})
            bindings.append(TextBinding(name, member.key, at, member.size, sha256(raw).digest(), selected))
        if len(bindings) != len(TABLES) or {b.table for b in bindings} != set(TABLES):
            fail('variant', 'All ten reviewed OPUS localization tables must be present exactly once')
        return tuple(sorted(bindings, key=lambda b: b.table))

    def assemble(self, graphics, texts):
        members = [ArchiveMember('image:' + m.key, m.name, m.size, Binding('image', m.key)) for m in graphics.members]
        for binding in texts:
            members.append(ArchiveMember('localization:' + binding.table, 'localization/' + binding.table + '.textasset',
                                         binding.size + len(binding.envelope), Binding('text', binding.table)))
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(graphics, texts))

    def inspect(self, sources, config, *, context):
        sources = frozen_mapping(sources, 554)
        self.inputs(sources, config, context)
        graphics = self.graphics.inspect(sources, CONFIG, context=context)
        texts = self.texts(sources, graphics)
        graphics = self.graphics.checked(sources, graphics, CONFIG, context)
        return self.assemble(graphics, texts)

    def checked(self, sources, index, config, context):
        self.inputs(sources, config, context)
        if type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot:
            fail('snapshot', 'Expected the original complete OPUS native snapshot')
        graphics = self.graphics.checked(sources, index.state.graphics, CONFIG, context)
        texts = self.texts(sources, graphics)
        fresh = self.assemble(graphics, texts)
        if not same(index, fresh) or any(index._members_by_key.get(m.key) is not m for m in index.members):
            fail('snapshot', 'Native OPUS source, actor metadata or member mapping changed')
        self.graphics.checked(sources, graphics, CONFIG, context)
        return fresh

    def text_bytes(self, sources, binding):
        raw = self.serialized.read(sources[self.primary], binding.offset, binding.size)
        if sha256(raw).digest() != binding.native_sha256:
            fail('conflict', 'Native OPUS localization changed during capture')
        return binding.envelope + raw

    def read_member(self, sources, index, key, output, config, *, context):
        self.read_members(sources, index, (key,), lambda _: Borrowed(output), config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        sources = frozen_mapping(sources, 554)
        fresh = self.checked(sources, index, config, context)
        if type(keys) is not tuple or len(keys) > len(fresh.members) or any(type(k) is not str for k in keys) or len(set(keys)) != len(keys) or not callable(open_output):
            fail('contract', 'Native OPUS batches require unique ordered member keys')
        texts = {b.table: b for b in fresh.state.texts}
        # Preserve factory/consumer request order, including interleaved kinds.
        position = 0
        while position < len(keys):
            member = fresh.member(keys[position])
            if member.state.kind == 'text':
                with CheckedOutput(open_output(member.key), sources) as output:
                    _write(output, self.text_bytes(sources, texts[member.state.key]))
                position += 1
            else:
                end = position
                while end < len(keys) and fresh.member(keys[end]).state.kind == 'image':
                    end += 1
                chosen = tuple(fresh.member(key).state.key for key in keys[position:end])
                aliases = {fresh.member(key).state.key: key for key in keys[position:end]}
                self.graphics.read_members(sources, fresh.state.graphics, chosen,
                    lambda key: CheckedOutput(open_output(aliases[key]), sources), CONFIG, context=context)
                position = end
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        sources, outputs = frozen_mapping(sources, 554), frozen_mapping(outputs, 554)
        targets = frozen_mapping(replacements)
        fresh = self.checked(sources, index, config, context)
        if set(outputs) != set(sources):
            fail('sources', 'Exact complete OPUS native outputs required')
        source_ids = {identity(s) for s in sources.values()}
        sink_ids = [identity(s) for s in outputs.values()]
        if any(_size(s) for s in outputs.values()) or len(set(sink_ids)) != len(sink_ids) or source_ids.intersection(sink_ids):
            fail('stream', 'Native outputs must be empty and independent')
        texts = {b.table: b for b in fresh.state.texts}
        images, text_changes = {}, {}
        for key, incoming in targets.items():
            member = fresh.member(key)
            if any(_aliases(incoming, s) for s in (*sources.values(), *outputs.values())):
                fail('stream', 'Native replacements cannot alias sources or outputs')
            if member.state.kind == 'image':
                images[member.state.key] = incoming
                continue
            binding = texts[member.state.key]
            size = _size(incoming)
            if not 8 <= size <= 6 * 1024**2:
                fail('limit', 'Bounded native OPUS text replacement required')
            raw = self.serialized.read(incoming, 0, size)
            if _size(incoming) != size or self.serialized.read(incoming, 0, size) != raw:
                fail('conflict', 'Native text replacement changed during capture')
            original = self.text_bytes(sources, binding)
            if template(raw, binding.table) != template(original, binding.table):
                fail('metadata', 'Text edits changed native controls, actors, keys or unselected language data')
            if raw != original:
                text_changes[binding.object_key] = BytesIO(raw[len(binding.envelope):])
        self.checked(sources, index, config, context)
        if not text_changes:
            self.graphics.rebuild(sources, fresh.state.graphics, images, outputs, CONFIG, context=context)
        else:
            with tempfile.SpooledTemporaryFile(max_size=2 * 1024**2) as stage:
                image_outputs = dict(outputs)
                image_outputs[self.primary] = stage
                self.graphics.rebuild(sources, fresh.state.graphics, images, image_outputs, CONFIG, context=context)
                # TextAsset IDs/opaque original bodies survive graphics appends.
                native_index = self.serialized.inspect(stage, SERIAL)
                for binding in fresh.state.texts:
                    member = native_index.member(binding.object_key)
                    raw = self.serialized.read(stage, native_index.state.data_offset + member.state.relative_offset, member.size)
                    if sha256(raw).digest() != binding.native_sha256:
                        fail('conflict', 'Graphics stage changed an unrelated localization object')
                self.serialized.rebuild(stage, native_index, text_changes, outputs[self.primary], SERIAL)
        self.checked(sources, index, config, context)
