# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild the known Da Capo startup scene with its native graphics and font."""

from base64 import b64decode
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import Struct, pack, pack_into, unpack_from
from zlib import decompress

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .mixed_package import MixedSerializedTexturePackageCodec, VARIANT as MIXED
from .snapshot import same
from .circus_startup import ENGINE, STOCK, STOCK_BYTES, read_scene


SCENE = 'DC3_Data/level0'
ASSET = 'DC3_Data/sharedassets0.assets'
RESOURCE = ASSET + '.resS'
PINS = {
    SCENE: (STOCK_BYTES, STOCK),
    ASSET: (1155280, 'dea3e96ffacecd0628978f4b418a9e97ac83d981fd2645fb3b13855e05337949'),
    RESOURCE: (731204, '55ee38d9621b825d451311ee4d646c3ed273195d2320969bdfd3c368f44c73b8'),
}
# The unchanged stock body survives both native append operations. Only the
# file length and these eight offset/size pairs can move in its prefix.
STOCK_ENTRIES = (
    (372, 4920, 116), (392, 5040, 108), (412, 5152, 112),
    (432, 5264, 112), (452, 5376, 112), (472, 5488, 116),
    (492, 5608, 1048672), (832, 1124568, 26616),
)
FONT = 'class-114/path-p30.object'
ATLAS = 'class-28/path-p13.texture2d'
OBJECT_DIGESTS = {
    FONT: '34e35d99056a177c4aa9c0fa33f01aa1aee86928d4efa7d569222f925995c317',
    ATLAS: '808615f197be56b936ca2aa91da9259751d17edff97ff57e241592ff407a8260',
}
SCENE_KEY = 'startup/level0'
SCENE_LIMIT = STOCK_BYTES + 2 * (788 + 1024 + 8)
GLYPH = Struct('<i7f')
FONT_RECORDS, FONT_COUNT = 168, 816
PIXELS, SIDE, TILE = 84, 1024, 36
TILE_PIN = '6ecbf946de4b9e090253cb625388a85a0a0c808769ec876626694c6a914e3e87'
OFL_PIN = 'cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a'
TEXTURE_CONFIG = {
    'variant': MIXED, 'unity_version': ENGINE['unity_version'],
    'asset_file': ASSET, 'resource_files': (RESOURCE,),
}


def fail(code, message):
    raise GameAssetError(code, message)


@lru_cache(maxsize=1)
def licensed_tiles():
    root = Path(__file__).parent
    try:
        raw = (root / 'circus_startup_glyph_tiles.json').read_bytes()
        license_bytes = (root / 'circus_startup_glyph_OFL.txt').read_bytes()
    except OSError as error:
        raise GameAssetError('font_resource', 'Startup glyph tiles require their bundled OFL notice') from error
    if sha256(raw).hexdigest() != TILE_PIN or sha256(license_bytes).hexdigest() != OFL_PIN:
        fail('font_resource', 'Startup glyph tiles or their OFL notice do not match the admitted resource')
    return tuple(
        (tile['codepoint'], tuple(tile['slot']), tuple(tile['metrics']),
         decompress(b64decode(tile['alpha_zlib_base64'])))
        for tile in json.loads(raw)['tiles']
    )


@dataclass(frozen=True)
class FontIndex:
    scene_size: int
    scene_digest: bytes
    textures: ArchiveIndex


class CircusStartupFontPackage:
    api_version, version = 2, '1.0.0'
    codec_id = 'vn_unity_container:circus-startup-font-package'
    variant = 'circus-unity55-startup-polish-glyphs-v1'
    can_write = True

    def __init__(self, cancellation=None):
        self.textures = MixedSerializedTexturePackageCodec(cancellation)
        self.serialized = self.textures.serialized

    @classmethod
    def validate_config(cls, config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid Da Capo startup font package configuration') from error
        if dict(config) != {'variant': cls.variant}:
            fail('config', 'Select the pinned Da Capo III R startup graphics and font package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        self.textures.validate_context(TEXTURE_CONFIG, context=context)

    def capture(self, sources, config, context):
        self.validate_context(config, context=context)
        try:
            streams = mapping(sources, len(PINS))
        except ValueError as error:
            raise GameAssetError('sources', 'Invalid Da Capo startup package input streams') from error
        if streams.keys() != PINS.keys():
            fail('sources', 'Startup font rebuild requires the scene, SerializedFile and resource sidecar')
        return streams

    def recover(self, copies):
        scene = copies[SCENE].getvalue()
        try:
            original, texts = read_scene(scene)
        except ValueError as error:
            raise GameAssetError('variant', 'Expected a canonical startup scene') from error
        asset = bytearray(copies[ASSET].getvalue()[:PINS[ASSET][0]])
        pack_into('>I', asset, 4, len(asset))
        for field, offset, size in STOCK_ENTRIES:
            pack_into('<II', asset, field, offset, size)
        resource = copies[RESOURCE].getvalue()[:PINS[RESOURCE][0]]
        stock = {SCENE: original, ASSET: bytes(asset), RESOURCE: resource}
        if any(sha256(data).hexdigest() != PINS[name][1] for name, data in stock.items()):
            fail('variant', 'The startup package does not retain its complete original files')
        return {key: BytesIO(data) for key, data in stock.items()}, texts

    def compose(self, stock, scene, texts, images, context):
        graphics = self.graphics(stock)
        index = self.textures.inspect(graphics, TEXTURE_CONFIG, context=context)
        ordered = {m.key: images[m.key] for m in index.members if m.key in images}
        if len(ordered) != len(images):
            fail('variant', 'Unknown startup texture projection')
        rebuilt = {name: BytesIO() for name in graphics}
        self.textures.rebuild(graphics, index, ordered, rebuilt, TEXTURE_CONFIG, context=context)
        if scene != stock[SCENE].getvalue():
            rebuilt[ASSET] = self.supplement(rebuilt[ASSET], texts)
        return {SCENE: scene} | {key: value.getvalue() for key, value in rebuilt.items()}

    def projections(self, copies, index):
        images = {}
        for member in index.members:
            if member.key != SCENE_KEY:
                sink = BytesIO()
                self.textures.project(self.graphics(copies), member, sink)
                images[member.key] = sink
        return images

    def selected(self, sources, context):
        copies = {}
        limits = {SCENE: SCENE_LIMIT, ASSET: 2300000, RESOURCE: 2 * PINS[RESOURCE][0]}
        for name, (size, _) in PINS.items():
            stream = sources[name]
            count = _size(stream)
            if not size <= count <= limits[name]:
                fail('variant', f'Unexpected Da Capo III R source length for {name}')
            data = self.serialized.read(stream, 0, count)
            if _size(stream) != count or self.serialized.read(stream, 0, count) != data:
                fail('conflict', f'Startup stream changed during capture for {name}')
            copies[name] = BytesIO(data)
        stock, texts = self.recover(copies)
        textures = self.textures.inspect(self.graphics(copies), TEXTURE_CONFIG, context=context)
        keys = [member.key for member in textures.state.asset_index.members if member.name == ATLAS]
        if len(keys) != 1:
            fail('variant', 'Missing unique startup font atlas')
        atlas_key = keys[0]
        members = tuple(member for member in textures.members if member.state.object_key != atlas_key)
        raw = copies[SCENE].getvalue()
        state = FontIndex(len(raw), sha256(raw).digest(), textures)
        scene = ArchiveMember(SCENE_KEY, SCENE_KEY, state.scene_size)
        index = ArchiveIndex(self.codec_id, (scene, *members), state)
        if any(copies[name].getvalue() != stock[name].getvalue() for name in copies):
            expected = self.textures.inspect(self.graphics(stock), TEXTURE_CONFIG, context=context)
            sizes = {m.key: m.size for m in expected.members if m.state.object_key != atlas_key}
            if len(members) != 6 or sizes != {m.key: m.size for m in members}:
                fail('variant', 'Unexpected startup texture membership')
            canonical = self.compose(stock, raw, texts, self.projections(copies, index), context)
            if any(canonical[name] != copies[name].getvalue() for name in copies):
                fail('variant', 'Noncanonical startup graphics, font or sidecar bytes')
        return copies, index

    @staticmethod
    def graphics(streams):
        return {name: streams[name] for name in (ASSET, RESOURCE)}

    def inspect(self, sources, config, *, context):
        return self.selected(self.capture(sources, config, context), context)[1]

    def checked(self, sources, index, context):
        copies, fresh = self.selected(sources, context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(item.key) is not item for item in index.members)):
            fail('conflict', 'Da Capo startup package snapshot changed')
        return copies, fresh

    def read_member(self, sources, index, member_key, output, config, *, context):
        sources = self.capture(sources, config, context)
        copies, fresh = self.checked(sources, index, context)
        member = fresh.member(member_key)
        if any(_aliases(source, output) for source in sources.values()):
            fail('stream', 'Startup member output cannot alias any original')
        if member.key == SCENE_KEY:
            _write(output, copies[SCENE].getvalue())
        else:
            self.textures.read_member(self.graphics(copies), fresh.state.textures, member.key, output,
                TEXTURE_CONFIG, context=context)

    def supplement(self, asset, texts):
        index = self.serialized.inspect(asset, ENGINE)
        inputs = {}
        for member in index.members:
            if member.name in OBJECT_DIGESTS:
                body = BytesIO()
                self.serialized.read_member(asset, index, member.key, body, ENGINE)
                raw = body.getvalue()
                if sha256(raw).hexdigest() != OBJECT_DIGESTS[member.name]:
                    fail('conflict', 'The startup font or atlas already differs from its admitted stock object')
                inputs[member.name] = (member.key, raw)
        if inputs.keys() != OBJECT_DIGESTS.keys():
            fail('variant', 'Expected the admitted startup font and inline Alpha8 atlas')
        font_key, font = inputs[FONT]
        atlas_key, atlas = inputs[ATLAS]
        glyph_end = FONT_RECORDS + FONT_COUNT * GLYPH.size
        if (unpack_from('<I', font, FONT_RECORDS - 4)[0] != FONT_COUNT
                or unpack_from('<I', atlas, PIXELS - 4)[0] != SIDE * SIDE):
            fail('variant', 'Startup glyph records or atlas dimensions changed')
        available = {row[0] for row in GLYPH.iter_unpack(font[FONT_RECORDS:glyph_end])}
        required = {ord(char) for value in texts.values() for char in value} - available
        if not required:
            return asset
        tiles = tuple(tile for tile in licensed_tiles() if tile[0] in required)
        unsupported = required - {tile[0] for tile in tiles}
        if unsupported:
            labels = ', '.join(f'U+{codepoint:04X}' for codepoint in sorted(unsupported)[:8])
            fail('glyph_unsupported', f'The native Da Capo startup font lacks glyphs for {labels}')
        alpha, added = bytearray(atlas), bytearray()
        for codepoint, (x, y), metrics, tile in tiles:
            added.extend(GLYPH.pack(codepoint, *metrics))
            for row in range(TILE):
                begin = PIXELS + (y + row) * SIDE + x
                alpha[begin:begin + TILE] = tile[row * TILE:(row + 1) * TILE]
        prefix = font[:FONT_RECORDS - 4] + pack('<I', FONT_COUNT + len(tiles))
        font = prefix + font[FONT_RECORDS:glyph_end] + added + font[glyph_end:]
        output = BytesIO()
        self.serialized.rebuild(asset, index, {font_key: BytesIO(font), atlas_key: BytesIO(alpha)}, output, ENGINE)
        return output

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        sources = self.capture(sources, config, context)
        copies, fresh = self.checked(sources, index, context)
        try:
            outputs = mapping(outputs, len(PINS))
            replacements = mapping(replacements, len(fresh.members))
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid startup package output or replacements') from error
        if outputs.keys() != sources.keys():
            fail('sources', 'Startup font package requires exactly three native output streams')
        sinks = tuple(outputs.values())
        if (any(_aliases(source, sink) for source in sources.values() for sink in sinks)
                or any(_aliases(a, b) for i, a in enumerate(sinks) for b in sinks[i+1:])):
            fail('stream', 'Startup outputs must be independent of every original and each other')
        if any(_size(sink) != 0 for sink in sinks):
            fail('stream', 'Startup package outputs must be empty')
        for key, incoming in replacements.items():
            fresh.member(key)
            if any(_aliases(incoming, stream) for stream in (*sources.values(), *sinks)):
                fail('stream', 'Startup replacements must be independent of originals and outputs')

        scene = copies[SCENE].getvalue()
        incoming = replacements.pop(SCENE_KEY, None)
        if incoming is not None:
            size = _size(incoming)
            if not STOCK_BYTES <= size <= SCENE_LIMIT:
                fail('bounds', 'Startup scene replacement falls outside its exact native bounds')
            scene = self.serialized.read(incoming, 0, size)
            if self.serialized.read(incoming, 0, size) != scene or _size(incoming) != size:
                fail('conflict', 'Startup scene replacement changed during capture')
        try:
            _, texts = read_scene(scene)
        except ValueError as error:
            raise GameAssetError('variant', 'Startup replacement is not a canonical native text edit') from error

        stock, _ = self.recover(copies)
        images = self.projections(copies, fresh)
        images.update(replacements)
        rebuilt = self.compose(stock, scene, texts, images, context)
        self.checked(sources, index, context)
        for name, data in rebuilt.items():
            for offset in range(0, len(data), 65536):
                self.serialized.check()
                _write(outputs[name], data[offset:offset+65536])
