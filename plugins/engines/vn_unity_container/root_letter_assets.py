"""Root Letter native Unity resources with dialogue and streamed graphics.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .archive import _aliases, _size, _write
from .root_letter_dialogue import FOOTER, MARKER as DIALOGUE, RootLetterDialogue, VARIANT as BINL, table
from .root_letter_texture import MAX_NATIVE, Streamed, projection, streamed
from .root_letter_v15 import RootLetterSerialized, VARIANT as SERIALIZED

ID = 'vn_unity_container:root-letter-assets'
VARIANT = 'root-letter-resources-stream-v1'
ASSETS = 'RootLetter_Data/resources.assets'
STREAM = 'RootLetter_Data/resources.assets.resS'
CONFIG = {'variant': SERIALIZED}
CHUNK = 4 * 1024 * 1024
MAX_STREAM = 3 * 1024 * 1024 * 1024
ROOT_NAMES = {'resources', 'sharedassets1', 'sharedassets2', 'sharedassets3', 'sharedassets4', 'sharedassets5'}


def fail(code, message):
    raise GameAssetError(code, message)


def slug(name):
    return re.sub(r'[^A-Za-z0-9_-]+', '-', name).strip('-')[:64] or 'native'


def paths(config):
    assets = f'RootLetter_Data/{config.get("resource", "resources")}.assets'
    return assets, assets + '.resS'


def bytes_at(source, start, size):
    source.seek(start)
    for offset in range(0, size, CHUNK):
        length = min(CHUNK, size - offset)
        value = source.read(length)
        if type(value) is not bytes or len(value) != length:
            fail('stream', 'Root Letter resource stream changed during bounded read')
        yield value


def digest(source, size):
    result = sha256()
    for data in bytes_at(source, 0, size):
        result.update(data)
    if _size(source) != size:
        fail('conflict', 'Root Letter resource stream changed during fingerprinting')
    return result.digest()


@dataclass(frozen=True, slots=True)
class Binding:
    native_key: str
    start: int
    size: int
    texture: Streamed | None


class RootLetterAssets:
    api_version = 2
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    archive_config = CONFIG
    allow_inline = False
    dialogue_format = RootLetterDialogue
    dialogue_config = {'variant': BINL}
    native_paths = staticmethod(paths)

    def __init__(self):
        self.archive = RootLetterSerialized()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) not in ({'variant'}, {'variant', 'resource'})
                or config['variant'] != VARIANT or type(config.get('resource', 'resources')) is not str
                or config.get('resource', 'resources') not in ROOT_NAMES):
            fail('config', 'Select the explicit Root Letter resources package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            fail('context', 'This Unity v15 resource package requires English as the source locale')

    def dialogue_name(self, assets, start, size):
        if not 80 <= size <= 2 * 1024 * 1024 + 4096:
            return None
        signature = self.archive.read(assets, start + size - FOOTER.size - 4, FOOTER.size)
        facts = FOOTER.unpack(signature)
        if facts[:8] != DIALOGUE or facts[10] != 32 or facts[12] != 4:
            return None
        raw = self.archive.read(assets, start, size)
        _, parsed = table(raw)
        return parsed.prefix[4:].rstrip(b'\0').decode('utf8')

    @staticmethod
    def archive_digest(native):
        return native.state.digest

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        asset_name, stream_name = self.native_paths(config)
        if not isinstance(sources, Mapping) or set(sources) != {asset_name, stream_name}:
            fail('sources', 'Root Letter requires both original resources.assets files')
        assets, resource = sources[asset_name], sources[stream_name]
        native = self.archive.inspect(assets, self.archive_config)
        stream_size = _size(resource)
        if not 1 <= stream_size <= MAX_STREAM:
            fail('bounds', 'Root Letter texture stream exceeds its native byte budget')
        members, bindings, extents = [], {}, []
        for member in native.members:
            row = member.state
            if row.class_id not in (28, 49) or row.type_id < 0:
                continue
            start = native.state.data_offset + row.relative_offset
            if row.class_id == 28:
                if not 1 <= row.size <= (MAX_NATIVE if self.allow_inline else 1024):
                    fail('variant', 'Root Letter Texture2D object exceeds its metadata-only bounds')
                texture = streamed(self.archive.read(assets, start, row.size), stream_size,
                                   stream_name.rsplit('/', 1)[1], allow_inline=self.allow_inline)
                if texture is None:
                    continue
                key = f'texture-{row.ordinal:06d}'
                name = f'images/{slug(texture.name)}--{row.path_id}.texture'
                size = texture.length + len(texture.header)
                if not texture.inline:
                    extents.append((texture.offset, texture.offset + texture.length))
            else:
                try:
                    native_name = self.dialogue_name(assets, start, row.size)
                except FormatError as error:
                    raise GameAssetError('variant', 'Unity v15 dialogue candidate did not qualify') from error
                if native_name is None:
                    continue
                texture = None
                key = f'dialogue-{row.ordinal:06d}'
                name = f'dialogue/{slug(native_name)}--{row.path_id}.binl'
                size = row.size
            members.append(ArchiveMember(key, name, size))
            bindings[key] = Binding(member.key, start, row.size, texture)
        extents.sort()
        if any(a[1] > b[0] for a, b in zip(extents, extents[1:])):
            fail('bounds', 'Root Letter Texture2D payloads overlap in the native stream')
        state = (self.archive_digest(native), digest(resource, stream_size))
        return ArchiveIndex(self.codec_id, tuple(members), state), native, bindings

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def checked(self, sources, index, config, context):
        fresh, native, bindings = self.snapshot(sources, config, context)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'Root Letter native sources changed after inspection')
        return native, bindings

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def target(_key):
            yield output
        self.read_members(sources, index, (key,), target, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        _, bindings = self.checked(sources, index, config, context)
        asset_name, stream_name = self.native_paths(config)
        assets, stream = sources[asset_name], sources[stream_name]
        if (type(keys) is not tuple or len(keys) > len(bindings) or len(set(keys)) != len(keys)
                or set(keys) - set(bindings)):
            fail('members', 'Root Letter needs known distinct asset member keys')
        for key in keys:
            item = bindings[key]
            texture = item.texture
            with open_output(key) as output:
                if any(_aliases(output, source) for source in sources.values()):
                    fail('stream', 'Root Letter member output aliases a native source')
                if texture is None:
                    for data in bytes_at(assets, item.start, item.size):
                        _write(output, data)
                else:
                    _write(output, texture.header)
                    source, start = ((assets, item.start + texture.offset) if texture.inline else (stream, texture.offset))
                    for data in bytes_at(source, start, texture.length):
                        _write(output, data)
        if (digest(assets, _size(assets)), digest(stream, _size(stream))) != index.state:
            fail('conflict', 'Root Letter native resources changed during batch reads')

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        native, bindings = self.checked(sources, index, config, context)
        asset_name, stream_name = self.native_paths(config)
        assets, stream = sources[asset_name], sources[stream_name]
        if (not isinstance(replacements, Mapping) or set(replacements) - set(bindings)
                or not isinstance(outputs, Mapping) or set(outputs) != {asset_name, stream_name}):
            fail('sources', 'Root Letter rebuild requires known assets and both original outputs')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i + 1:]):
            fail('stream', 'Root Letter rebuild streams must be independent')
        if _size(outputs[asset_name]) or _size(outputs[stream_name]):
            fail('stream', 'Root Letter requires empty output files')
        objects, textures = {}, {}
        dialogue = self.dialogue_format()
        for key, replacement in replacements.items():
            item = bindings[key]
            size = _size(replacement)
            if not 1 <= size <= 64 * 1024 * 1024:
                fail('bounds', 'Root Letter replacement exceeds its native byte budget')
            raw = b''.join(bytes_at(replacement, 0, size))
            if item.texture is None:
                try:
                    old = self.archive.read(assets, item.start, item.size)
                    original = dialogue.parse(old, self.dialogue_config)
                    rebuilt = dialogue.parse(raw, self.dialogue_config)
                    edits = {after.key: after.source for before, after in zip(original.units, rebuilt.units, strict=True)
                             if after.source != before.source}
                    if dialogue.render(original, edits, self.dialogue_config) != raw:
                        fail('variant', 'Root Letter replacement changed data outside editable native text')
                except (FormatError, ValueError) as error:
                    raise GameAssetError('variant', 'Root Letter replacement dialogue did not qualify') from error
                objects[item.native_key] = BytesIO(raw)
            else:
                texture = item.texture
                if len(raw) != len(texture.header) + texture.length or not raw.startswith(texture.header):
                    fail('variant', 'Root Letter replacement cannot alter native texture stream geometry')
                projection(raw)
                pixels = raw[len(texture.header):]
                if texture.inline:
                    old = self.archive.read(assets, item.start, item.size)
                    at = texture.offset
                    objects[item.native_key] = BytesIO(old[:at] + pixels + old[at + texture.length:])
                else:
                    textures[texture.offset] = pixels
        self.archive.rebuild(assets, native, objects, outputs[asset_name], self.archive_config)
        expected = sha256()
        stream_size = _size(stream)
        at = 0
        for start, data in sorted(textures.items()):
            for chunk in bytes_at(stream, at, start - at):
                expected.update(chunk)
                _write(outputs[stream_name], chunk)
            for chunk in bytes_at(stream, start, len(data)):
                expected.update(chunk)
            for offset in range(0, len(data), CHUNK):
                _write(outputs[stream_name], data[offset:offset + CHUNK])
            at = start + len(data)
        for chunk in bytes_at(stream, at, stream_size - at):
            expected.update(chunk)
            _write(outputs[stream_name], chunk)
        if _size(stream) != stream_size or expected.digest() != index.state[1]:
            fail('conflict', 'Root Letter source texture volume changed while rebuilding')
