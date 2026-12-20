# SPDX-License-Identifier: GPL-3.0-only
"""Exact WEE HD native RGBA32 and scoped XML with a read-only vendor player."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .archive import _aliases, _size, _write
from .coffee2_stream_package import TextRecord
from .freeze import configuration as capture_config, mapping as capture_map
from .simple_textasset import decode
from .snapshot import same
from .wee_hd_locale_package import WeeHdContextualTextures
from .wee_hd_rgba_graphics import WeeRgbaPhysical


CID = 'vn_unity_container:wee-hd-native-rgba32-and-xml'
VERSION = 'wee-hd-unity2018-native-rgba32-with-context-v1'
LOADER_SHA = '97e7152e01b20db787f4dbb8c5ad3efb8061c9be6235d7625c63617f51933888'
LAYOUTS = ('WEE1 HD', 'WEE2 HD')
ASSETS = ('resources.assets', 'sharedassets1.assets', 'globalgamemanagers.assets')
TEXT_LIMIT = 2 * 1024**2
BATCH_TEXT_LIMIT = 32 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Binding:
    source: int
    key: str


@dataclass(frozen=True)
class Snapshot:
    images: tuple
    text: ArchiveIndex
    locale: tuple[str, str]


def pin(config):
    try:
        options = capture_config(config)
    except ValueError as error:
        raise GameAssetError('config', 'Unstable WEE HD closure configuration') from error
    if (not isinstance(options, Mapping) or set(options) != {'variant', 'edition', 'dialogue'}
            or options['variant'] != VERSION or options['edition'] not in LAYOUTS):
        fail('config', 'Choose an exact WEE HD vendor-qualified profile')
    root = options['edition']
    prefix = f'{root}/WEE{LAYOUTS.index(root) + 1}_Data/'
    dialogue = options['dialogue']
    WeeHdContextualTextures.validate_config(dialogue)
    if dialogue['asset_file'] != prefix + 'resources.assets' or dialogue['resource_files'] != (prefix + 'resources.assets.resS',):
        fail('config', 'Exact WEE HD narrative groups are required')
    return root, prefix, dialogue


class WeeHdRgbaAssets:
    api_version = 2
    batch_read_api_version = 1
    codec_id = CID
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.physical = WeeRgbaPhysical(cancellation)
        self.text = WeeHdContextualTextures(cancellation)

    @staticmethod
    def validate_config(config):
        pin(config)

    def validate_context(self, config, *, context):
        self.text.validate_context(pin(config)[2], context=context)

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        root, prefix, dialogue = pin(config)
        groups = tuple((prefix + leaf, prefix + leaf + '.resS') for leaf in ASSETS)
        readonly = root + '/UnityPlayer.dll'
        ordered = {file for pair in groups for file in pair} | {readonly}
        streams = capture_map(sources, len(ordered))
        if set(streams) != ordered or any(_aliases(first, second) for i,first in enumerate(streams.values())
                                         for second in list(streams.values())[i + 1:]):
            fail('sources', 'Exact distinct WEE HD graphics and player sources required')
        self.check_loader(streams[readonly])
        return streams, groups, readonly, dialogue

    def check_loader(self, stream, output=None):
        count = _size(stream)
        if count != 23379848:
            fail('loader', 'Exact WEE HD vendor player extent is required')
        digest = sha256()
        for raw in self.physical.serialized.blocks(stream, 0, count):
            digest.update(raw)
            if output is not None:
                _write(output, raw)
        if digest.hexdigest() != LOADER_SHA:
            fail('loader', 'Exact WEE HD vendor player fingerprint is required')

    @staticmethod
    def group_params(files):
        asset, sidecar = files
        from .texture_package import VARIANT

        return {'variant': VARIANT, 'unity_version': '2018.4.36f1', 'asset_file': asset, 'resource_files': [sidecar]}

    def index(self, streams, groups, dialogue, context):
        images = tuple(self.physical.inspect({name: streams[name] for name in files}, self.group_params(files), context=context)
                       for files in groups)
        text_index = self.text.inspect({name: streams[name] for name in groups[0]}, dialogue, context=context)
        if not same(text_index.state.asset_index, images[0].state.asset_index):
            fail('conflict', 'The XML and image views observed different native directories')
        if text_index.state.files != images[0].state.files:
            fail('conflict', 'The XML and image views observed different physical inputs')
        members = []
        for ordinal, index in enumerate(images):
            for item in index.members:
                members.append(ArchiveMember(f'img-{ordinal + 1}-{item.key}', f'images-{ordinal + 1}/{item.name}',
                                             item.size, Binding(ordinal, item.key)))
        for item in text_index.members:
            if type(item.state) is TextRecord:
                members.append(ArchiveMember(f'txt-{item.key}', item.name, item.size, Binding(-1, item.key)))
        return ArchiveIndex(CID, tuple(members), Snapshot(images, text_index, (context.source_locale, context.target_locale)))

    def inspect(self, sources, config, *, context):
        streams, groups, loader, dialogue = self.inputs(sources, config, context)
        result = self.index(streams, groups, dialogue, context)
        self.check_loader(streams[loader])
        return result

    def checked(self, sources, original, config, context):
        streams, groups, loader, dialogue = self.inputs(sources, config, context)
        fresh = self.index(streams, groups, dialogue, context)
        if not same(original, fresh) or any(original._members_by_key.get(member.key) is not member for member in original.members):
            fail('index', 'Exact WEE HD native, asset and locale snapshot has changed')
        return streams, groups, loader, dialogue, fresh

    def read_member(self, sources, index, key, output, config, *, context):
        from contextlib import nullcontext

        self.read_members(sources, index, (key,), lambda _: nullcontext(output), config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        streams, groups, loader, _, fresh = self.checked(sources, index, config, context)
        if (type(keys) is not tuple or len(keys) > len(fresh.members) or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('contract', 'Expected bounded unique WEE HD keys and output factory')
        records = tuple(fresh.member(key) for key in keys)
        for row in records:
            binding = row.state
            with open_output(row.key) as output:
                if any(_aliases(output, source) for source in streams.values()):
                    fail('stream', 'Native WEE HD output aliases an original stream')
                if binding.source == -1:
                    leaf = fresh.state.text.member(binding.key)
                    self.text.native.project(streams, leaf, output)
                else:
                    leaf = fresh.state.images[binding.source].member(binding.key)
                    self.physical.project(streams, leaf, output)
        self.checked(sources, index, config, context)

    def checked_text(self, source, index, items):
        parsed, sizes = {}, 0
        for key, incoming in items.items():
            entry = index.member(key)
            old = self.physical.serialized.read(source, entry.state.offset, entry.size)
            length = _size(incoming)
            if not 8 <= length <= TEXT_LIMIT or sizes + length > BATCH_TEXT_LIMIT:
                fail('limit', 'WEE HD native XML exceeds its bounded extent')
            new = self.physical.serialized.read(incoming, 0, length)
            if _size(incoming) != length or self.physical.serialized.read(incoming, 0, length) != new:
                fail('conflict', 'WEE HD native XML changed during capture')
            self.text.native.validate_text_replacement(entry.state, old, new)
            old_xml, new_xml = decode(old), decode(new)
            old_header, new_header = old_xml.text.split('<row', 1)[0], new_xml.text.split('<row', 1)[0]
            if old_header != new_header:
                fail('metadata', 'Preserve the exact WEE HD XML resource identity')
            if old != new:
                parsed[key] = BytesIO(new)
            sizes += length
        return parsed

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, groups, loader, _, fresh = self.checked(sources, index, config, context)
        results = capture_map(outputs, len(streams))
        edits = capture_map(replacements, len(fresh.members))
        sinks = list(results.values())
        if (set(results) != set(streams) or any(_size(sink) or sink.tell() for sink in sinks)
                or any(_aliases(sink, original) for sink in sinks for original in (*streams.values(), *edits.values()))
                or any(_aliases(sink, other) for i,sink in enumerate(sinks) for other in sinks[i+1:])):
            fail('stream', 'Native WEE output streams must be distinct and empty')
        buckets = {-1: {}, **{i: {} for i in range(len(groups))}}
        for key, source in edits.items():
            record = fresh.member(key).state
            buckets[record.source][record.key] = source
        asset = groups[0][0]
        native_text = self.checked_text(streams[asset], fresh.state.text, buckets[-1])
        for ordinal, files in enumerate(groups):
            inputs = {name: streams[name] for name in files}
            outputs = {name: results[name] for name in files}
            cfg = self.group_params(files)
            texture_edits = buckets[ordinal]
            if ordinal or not native_text:
                if texture_edits:
                    self.physical.rebuild(inputs, fresh.state.images[ordinal], texture_edits, outputs, cfg, context=context)
                else:
                    origin = {name: (size, digest) for name, size, digest in fresh.state.images[ordinal].state.files}
                    for name, source in inputs.items():
                        size, witness = origin[name]
                        digest = sha256()
                        for part in self.physical.serialized.blocks(source, 0, size):
                            digest.update(part)
                            _write(outputs[name], part)
                        if digest.digest() != witness:
                            fail('conflict', 'Native original changed during unchanged export')
                continue
            with TemporaryFile() as graphics:
                self.physical.rebuild(inputs, fresh.state.images[ordinal], texture_edits,
                                      outputs | {asset: graphics}, cfg, context=context)
                serialized = self.physical.serialized
                settings = self.physical.serialized_config(cfg)
                catalog = serialized.inspect(graphics, settings)
                if any(catalog.member(key).state.class_id != 49 for key in native_text):
                    fail('index', 'Projected WEE HD XML changed its native type')
                serialized.rebuild(graphics, catalog, native_text, outputs[asset], settings)
        self.check_loader(streams[loader], results[loader])
        self.checked(sources, index, config, context)
