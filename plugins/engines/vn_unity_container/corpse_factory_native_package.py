# SPDX-License-Identifier: GPL-3.0-only
"""Corpse Factory native graphics and localization sharing one physical source graph.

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
from .corpse_factory_graphics_package import CorpseFactoryGraphicsPackage, VARIANT as GRAPHICS
from .corpse_factory_rgba import UNITY
from .corpse_factory_literals import CorpseFactoryLiterals, VARIANT as LITERALS, template as literal_template
from .corpse_factory_ui import CorpseFactoryUi, VARIANT as UI
from .corpse_factory_ui_text import CorpseFactoryUiText
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .somnium2_rgba_package import frozen_config, frozen_mapping, identity, CheckedOutput, Borrowed
from .archive import _size, _aliases, _write
from .snapshot import same

VARIANT = 'corpse-factory-reviewed-complete-native-localization-v1'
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
    codec = text_codec(table)
    return literal_template(codec.parse(raw, {'variant': codec.variant}))


def text_codec(table):
    if table.startswith('script:'):
        return CorpseFactoryLiterals()
    return CorpseFactoryUiText() if table.startswith('ui-text:') else CorpseFactoryUi()


class CorpseFactoryNativePackage:
    api_version, version, can_write, batch_read_api_version = 2, '1.0.0', True, 1
    codec_id = 'vn_unity_container:corpse-factory-complete-native-localization'

    def __init__(self, cancellation=None):
        self.graphics = CorpseFactoryGraphicsPackage(cancellation)
        self.serialized = SerializedArchiveCodec(cancellation)
        self.required = self.graphics.required
        self.primary = 'CORPSE FACTORY_Data/resources.assets'

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config)) != {'variant': VARIANT}:
            fail('config', 'Select the reviewed complete Corpse Factory native localization group')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            fail('context', 'This exact native recipe selects English source columns')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        self.graphics.inputs(sources, CONFIG, context)

    def texts(self, sources, graphics):
        native = graphics.state.children[0].state.asset_index
        bindings = []
        counts = {21: 0, 60: 0, 49: 0, 90: 0, 137: 0, 138: 0}
        for member in native.members:
            record = member.state
            if record.class_id != 114 or record.type_id not in counts:
                continue
            at = native.state.data_offset + record.relative_offset
            raw = self.serialized.read(sources[self.primary], at, member.size)
            kind = 'script' if record.type_id == 21 else 'ui' if record.type_id == 60 else 'ui-text'
            table = kind + ':' + str(record.path_id)
            codec = text_codec(table)
            codec.parse(raw, {'variant': codec.variant})
            bindings.append(TextBinding(table, member.key, at, member.size, sha256(raw).digest(), b''))
            counts[record.type_id] += 1
        if counts != {21: 23, 60: 192, 49: 312, 90: 10, 137: 4, 138: 3}:
            fail('variant', 'All reviewed native Script, DefaultUI and initial UI text objects must be present')
        return tuple(sorted(bindings, key=lambda b: b.table))

    def assemble(self, graphics, texts):
        members = [ArchiveMember('image:' + m.key, m.name, m.size, Binding('image', m.key)) for m in graphics.members]
        for binding in texts:
            members.append(ArchiveMember('localization:' + binding.table, binding.table.replace(':', '/') + '.object',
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
            fail('snapshot', 'Expected the original complete Corpse Factory native snapshot')
        graphics = self.graphics.checked(sources, index.state.graphics, CONFIG, context)
        texts = self.texts(sources, graphics)
        fresh = self.assemble(graphics, texts)
        if not same(index, fresh) or any(index._members_by_key.get(m.key) is not m for m in index.members):
            fail('snapshot', 'Native Corpse Factory source, actor metadata or member mapping changed')
        self.graphics.checked(sources, graphics, CONFIG, context)
        return fresh

    def text_bytes(self, sources, binding):
        raw = self.serialized.read(sources[self.primary], binding.offset, binding.size)
        if sha256(raw).digest() != binding.native_sha256:
            fail('conflict', 'Native Corpse Factory localization changed during capture')
        return binding.envelope + raw

    def read_member(self, sources, index, key, output, config, *, context):
        self.read_members(sources, index, (key,), lambda _: Borrowed(output), config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        sources = frozen_mapping(sources, 554)
        fresh = self.checked(sources, index, config, context)
        if type(keys) is not tuple or len(keys) > len(fresh.members) or any(type(k) is not str for k in keys) or len(set(keys)) != len(keys) or not callable(open_output):
            fail('contract', 'Native Corpse Factory batches require unique ordered member keys')
        texts = {b.table: b for b in fresh.state.texts}
        # Preserve factory/consumer request order, including interleaved kinds.
        position = 0
        while position < len(keys):
            member = fresh.member(keys[position])
            if member.state.kind == 'text':
                with CheckedOutput(open_output(member.key), sources) as output:
                    raw = self.text_bytes(sources, texts[member.state.key])
                    for offset in range(0, len(raw), 65536):
                        _write(output, raw[offset:offset + 65536])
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
            fail('sources', 'Exact complete Corpse Factory native outputs required')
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
            if not 8 <= size <= 20 * 1024**2:
                fail('limit', 'Bounded native Corpse Factory text replacement required')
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
                # Script/UI IDs/opaque original bodies survive graphics appends.
                native_index = self.serialized.inspect(stage, SERIAL)
                for binding in fresh.state.texts:
                    member = native_index.member(binding.object_key)
                    raw = self.serialized.read(stage, native_index.state.data_offset + member.state.relative_offset, member.size)
                    if sha256(raw).digest() != binding.native_sha256:
                        fail('conflict', 'Graphics stage changed an unrelated localization object')
                self.serialized.rebuild(stage, native_index, text_changes, outputs[self.primary], SERIAL)
        self.checked(sources, index, config, context)
