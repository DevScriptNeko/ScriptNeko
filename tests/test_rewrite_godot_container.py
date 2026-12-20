# SPDX-License-Identifier: GPL-3.0-only
"""Portable original synthetic Godot fixtures; no game or audit dependencies."""
from dataclasses import replace
from contextlib import contextmanager
from hashlib import md5, sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from plugins.vn_godot_container import archive as A, image as I
from plugins.vn_godot_container import until_embedded
from plugins.vn_godot_container.batch_archive import GodotBatchArchiveCodec
from plugins.vn_godot_container.plugin import setup
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets import workspace as W
from scriptneko.game_patches import delta
from scriptneko.sdk import (Cancellation, GameAssetError, NativePackageContext, PluginContext, PluginError,
    decode_png_rgba, encode_rgba_png, profile_from_dict)

ARCHIVE_CONFIG = {'variant': A.VARIANT, 'projection_suffixes': ['.bin', '.ctex']}
CONTEXT = NativePackageContext('en', 'pl')


def native_image(width, height, colour, *, storage=1, channels='RGBA', label='owned'):
    """Standard raster encoder only; independent of the engine codec writer."""
    target = BytesIO()
    with Image.new('RGBA', (width, height), colour) as rgba:
        with rgba.convert(channels) as surface:
            if storage == 1:
                metadata = PngImagePlugin.PngInfo(); metadata.add_text('Owned fixture', label)
                surface.save(target, 'PNG', pnginfo=metadata, compress_level=1)
            else:
                surface.save(target, 'WEBP', lossless=True, exact=True, method=0,
                    xmp=('<owned>' + label + '</owned>').encode())
    return target.getvalue()


def ctex(*, independent=False, descriptor=5, storage=1, width=4, height=4, mixed=False):
    dimensions, levels, ordinal = (width, height), [], 0
    while True:
        colour = (17 + (23 * ordinal if independent else 0), 31, 53, 137 if descriptor == 5 else 255)
        channels = 'RGB' if descriptor == 4 or mixed and width == height == 1 else 'RGBA'
        levels.append(native_image(width, height, colour, storage=storage, channels=channels, label=str(ordinal)))
        if width == height == 1: break
        width, height, ordinal = max(1, width // 2), max(1, height // 2), ordinal + 1
    width, height = dimensions; mips = len(levels) - 1
    header = b'GST2' + struct.pack('<8I', 1, width, height, (1 << 23) if mips else 0, 0xffffffff, 0, 0, 0)
    header += struct.pack('<IHHII', storage, width, height, mips, descriptor)
    return header + b''.join(struct.pack('<I', len(raw)) + raw for raw in levels)


def native_levels(raw):
    position, levels = 52, []
    for _ in range(struct.unpack_from('<I', raw, 44)[0] + 1):
        size = struct.unpack_from('<I', raw, position)[0]; position += 4
        levels.append(raw[position:position + size]); position += size
    assert position == len(raw)
    return levels


def mode_vector(raw):
    result = []
    for native in native_levels(raw):
        with Image.open(BytesIO(native)) as image:
            image.load(); result.append(image.mode)
    return tuple(result)


def pck(entries):
    """Original standalone editor16 directory/body fixture, with opaque member."""
    directory, body = bytearray(), bytearray()
    for name, raw in entries:
        encoded = ('res://' + name).encode(); encoded += bytes(-len(encoded) % 4)
        directory += struct.pack('<I', len(encoded)) + encoded
        directory += struct.pack('<QQ', len(body), len(raw)) + md5(raw, usedforsecurity=False).digest() + bytes(4)
        body += raw
    base = (100 + len(directory) + 15) // 16 * 16
    header = b'GDPC' + struct.pack('<4IIQ', 2, 4, 1, 4, 0, base) + bytes(64) + struct.pack('<I', len(entries))
    return header + directory + bytes(base - 100 - len(directory)) + body, base


def edited(png, *, alpha=None):
    width, height, pixels = decode_png_rgba(png)
    changed = bytearray(pixels); changed[0] ^= 73
    if alpha is not None: changed[3] = alpha
    return encode_rgba_png(width, height, bytes(changed))


class GodotContainerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='owned-godot-portable-')
        self.addCleanup(temporary.cleanup); self.root = Path(temporary.name)

    def registry(self):
        context = PluginContext('vn_godot_container'); setup(context)
        registry = GameAssetRegistry()
        for codec in context.archive_codecs.values(): registry.register_archive_codec(codec)
        for codec in context.image_codecs.values(): registry.register_image_codec(codec)
        return registry

    def manager(self, enabled):
        folder = Path(A.__file__).resolve().parent
        destination = self.root / 'plugins/vn_godot_container'; destination.parent.mkdir(parents=True)
        shutil.copytree(folder, destination, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        settings = {'PLUGINS': {'vn_godot_container': {'enabled': enabled}}}
        manager = PluginManager(destination.parent, lambda: settings, data_root=self.root / 'state')
        self.addCleanup(manager.shutdown)
        registry = GameAssetRegistry(); manager.register_game_assets(registry)
        return manager, registry, settings

    def test_hosted_archive_and_image_use_live_invocation_cancellation(self):
        idle = SimpleNamespace(cancellation=Cancellation())
        host = SimpleNamespace(invocation=idle)
        context = PluginContext('vn_godot_container', host=host)
        setup(context)
        archive = context.archive_codecs[A.CODEC_ID]
        image = context.image_codecs[I.LoaderFirstGST2ImageCodec.codec_id]
        pack, _ = pck((('test.ctex', ctex()),))
        self.assertEqual(archive.inspect(BytesIO(pack), ARCHIVE_CONFIG).members[0].name, 'test.ctex')
        self.assertTrue(image.decode(ctex(), {'variant': I.VARIANT}).frames)
        host.invocation = SimpleNamespace(cancellation=Cancellation(lambda: True))
        for callback in (lambda: archive.inspect(BytesIO(pack), ARCHIVE_CONFIG),
                         lambda: image.decode(ctex(), {'variant': I.VARIANT})):
            with self.assertRaises(PluginError) as error:
                callback()
            self.assertEqual(error.exception.code, 'cancelled')

    def test_manifest_registration_and_explicit_config_are_portable(self):
        manifest = json.loads((Path(A.__file__).resolve().parent / 'plugin.json').read_bytes())
        validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default'])
        context = PluginContext('vn_godot_container'); setup(context)
        self.assertEqual(set(context.archive_codecs), set(manifest['archive_codecs']))
        self.assertEqual(set(context.image_codecs), set(manifest['image_codecs']))
        self.assertEqual((GodotBatchArchiveCodec.version, I.LoaderFirstGST2ImageCodec.version), ('1.2.0', '1.0.0'))
        self.assertEqual(context.archive_codecs[A.CODEC_ID].batch_read_api_version, 1)
        for config in ({}, {'variant': I.VARIANT, 'guess': True}, {'variant': True}):
            with self.assertRaises(GameAssetError): I.LoaderFirstGST2ImageCodec.validate_config(config)

    def test_BOX_RGB_RGBA_PNG_WebP_empty_equal_positive_fresh_native_vector(self):
        for storage in (1, 2):
            for descriptor in (4, 5):
                raw = ctex(storage=storage, descriptor=descriptor, width=5, height=3)
                codec = I.LoaderFirstGST2ImageCodec(); document = codec.decode(raw, I.CONFIG)
                self.assertEqual(document.state[5], I.MODE_BOX)
                self.assertEqual(codec.encode(document, {}, I.CONFIG), raw)
                self.assertEqual(codec.encode(document, {frame.frame_id: frame.png for frame in document.frames}, I.CONFIG), raw)
                target = edited(document.frames[0].png)
                changed = codec.encode(document, {document.frames[0].frame_id: target}, I.CONFIG)
                self.assertNotEqual(changed, raw); self.assertEqual(changed[:52], raw[:52])
                self.assertEqual(mode_vector(changed), mode_vector(raw))
                fresh = codec.decode(changed, I.CONFIG)
                self.assertEqual(decode_png_rgba(fresh.frames[0].png), decode_png_rgba(target))

    def test_independent_mixed_RGBA_RGB_edits_preserve_every_unselected_native_mip(self):
        for storage in (1, 2):
            raw = ctex(independent=True, mixed=True, storage=storage)
            codec = I.LoaderFirstGST2ImageCodec(); document = codec.decode(raw, I.CONFIG)
            self.assertEqual(document.state[5], I.MODE_MANUAL)
            self.assertEqual(mode_vector(raw), ('RGBA', 'RGBA', 'RGB'))
            self.assertEqual([frame.frame_id for frame in document.frames], ['mip-0-0', 'mip-1-0', 'mip-2-0'])
            self.assertEqual(codec.encode(document, {}, I.CONFIG), raw)
            self.assertEqual(codec.encode(document, {f.frame_id: f.png for f in document.frames}, I.CONFIG), raw)
            for ordinal in (0, 2):
                frame = document.frames[ordinal]; target = edited(frame.png)
                changed = codec.encode(document, {frame.frame_id: target}, I.CONFIG)
                before_levels, after_levels = native_levels(raw), native_levels(changed)
                self.assertEqual(mode_vector(changed), mode_vector(raw))
                for position in range(3):
                    if position != ordinal: self.assertEqual(before_levels[position], after_levels[position])
                fresh = codec.decode(changed, I.CONFIG)
                for position, after in enumerate(fresh.frames):
                    self.assertEqual(decode_png_rgba(after.png), decode_png_rgba(target if position == ordinal else document.frames[position].png))

    def test_embedded_binary_checks_each_layer_and_rebuilds_only_its_own_mips(self):
        codec = until_embedded.EmbeddedRGBA()
        config = {'variant': until_embedded.VARIANT, 'layout': 'fixture'}
        first, second, new = (bytes([v, 40, 60, 255]) for v in (10, 70, 125))
        # A 2x2 base and one 1x1 mip per independent layer.
        raw = b'RSRCa' + first * 5 + b'b' + second * 5 + b'end'
        layout = ('raw', len(raw) - 4, sha256(b'abend').hexdigest(), [(1, 2, 2, 1)] * 2)
        with patch.dict(until_embedded.TABLE, fixture=layout):
            doc = codec.decode(raw, config)
            self.assertEqual([f.frame_id for f in doc.frames], ['layer-001-mip-00', 'layer-002-mip-00'])
            self.assertEqual(codec.encode(doc, {}, config), raw)
            edit = {doc.frames[1].frame_id: encode_rgba_png(2, 2, new * 4)}
            self.assertEqual(codec.encode(doc, edit, config), b'RSRCa' + first * 5 + b'b' + new * 5 + b'end')
            with self.assertRaises(GameAssetError):
                codec.decode(raw[:-7] + first + b'end', config)

    def test_embedded_text_keeps_mips_independently_editable(self):
        codec = until_embedded.EmbeddedRGBA()
        config = {'variant': until_embedded.VARIANT, 'layout': 'fixture'}
        prefix, suffix = b'[gd_scene ]\nPackedByteArray(', b')\n'
        base = b'1, 2, 3, 255, ' * 4
        raw = prefix + base + b'8, 9, 10, 255' + suffix
        layout = ('text', 1024, sha256(prefix + suffix).hexdigest(), [(len(prefix), 2, 2, 1)])
        with patch.dict(until_embedded.TABLE, fixture=layout):
            doc = codec.decode(raw, config)
            self.assertEqual([f.frame_id for f in doc.frames], ['layer-001-mip-00', 'layer-001-mip-01'])
            edit = {doc.frames[1].frame_id: encode_rgba_png(1, 1, bytes([88, 99, 100, 255]))}
            self.assertEqual(codec.encode(doc, edit, config), prefix + base + b'88, 99, 100, 255' + suffix)

    def test_selected_RGB_alpha_is_typed_nonrepresentable(self):
        for raw, ordinal in ((ctex(descriptor=4), 0), (ctex(independent=True, mixed=True), 2)):
            codec = I.LoaderFirstGST2ImageCodec(); document = codec.decode(raw, I.CONFIG)
            frame = document.frames[ordinal]
            with self.assertRaises(GameAssetError) as refused:
                codec.encode(document, {frame.frame_id: edited(frame.png, alpha=0)}, I.CONFIG)
            self.assertEqual(refused.exception.code, 'nonrepresentable')

    def test_first_RGB_later_genuine_RGBA_alpha_loss_refuses(self):
        raw = bytearray(ctex(descriptor=5))
        levels = native_levels(bytes(raw))
        levels[0] = native_image(4, 4, (17, 31, 53, 255), channels='RGB')
        changed = bytes(raw[:52]) + b''.join(struct.pack('<I', len(item)) + item for item in levels)
        with self.assertRaises(GameAssetError): I.LoaderFirstGST2ImageCodec().decode(changed, I.CONFIG)

    def test_BOX_alpha_change_cannot_make_original_RGB_children_nonopaque(self):
        original = ctex()
        levels = [native_image(width, height, (17, 31, 53, 255), channels='RGBA' if ordinal == 0 else 'RGB')
            for ordinal, (width, height) in enumerate(((4, 4), (2, 2), (1, 1)))]
        raw = original[:52] + b''.join(struct.pack('<I', len(level)) + level for level in levels)
        codec = I.LoaderFirstGST2ImageCodec(); document = codec.decode(raw, I.CONFIG)
        self.assertEqual(document.state[5], I.MODE_BOX)
        with self.assertRaises(GameAssetError) as refused:
            codec.encode(document, {document.frames[0].frame_id: edited(document.frames[0].png, alpha=0)}, I.CONFIG)
        self.assertEqual(refused.exception.code, 'nonrepresentable')

    def test_STREAM_metadata_unknown_tail_and_late_truncation_are_not_fallbacks(self):
        original = ctex(independent=True)
        cases = [original[:-1], original + b'unknown']
        for offset, value in ((16, struct.unpack_from('<I', original, 16)[0] | 1 << 22), (24, 1), (48, 77)):
            raw = bytearray(original); struct.pack_into('<I', raw, offset, value); cases.append(bytes(raw))
        for raw in cases:
            with self.subTest(size=len(raw)), self.assertRaises(GameAssetError):
                I.LoaderFirstGST2ImageCodec().decode(raw, I.CONFIG)

    def test_forged_missing_snapshot_and_frame_identity_are_rejected(self):
        codec = I.LoaderFirstGST2ImageCodec(); document = codec.decode(ctex(independent=True), I.CONFIG)
        with self.assertRaises(GameAssetError): codec.encode(replace(document, state=('forged',)), {}, I.CONFIG)
        with self.assertRaises(GameAssetError):
            codec.encode(replace(document, frames=(replace(document.frames[0], frame_id='forged'), *document.frames[1:])), {}, I.CONFIG)
        missing = codec.decode(ctex(independent=True), I.CONFIG)
        object.__delattr__(missing, 'state')
        with self.assertRaises(GameAssetError): codec.encode(missing, {}, I.CONFIG)

    def test_document_mutation_during_checkpoint_is_rejected(self):
        active = [False]; selected = [None]
        def checkpoint():
            if active[0]: object.__setattr__(selected[0], 'state', ('changed during callback',))
        codec = I.LoaderFirstGST2ImageCodec(checkpoint)
        selected[0] = codec.decode(ctex(independent=True), I.CONFIG); active[0] = True
        with self.assertRaises(GameAssetError): codec.encode(selected[0], {}, I.CONFIG)

    def test_real_FileIO_public_batch_and_noop_preserve_complete_archive(self):
        registry = self.registry()
        values = [('owned/a.ctex', ctex()), ('owned/mixed.ctex', ctex(independent=True, mixed=True)), ('owned/opaque.bin', b'Owned opaque bytes')]
        raw, _base = pck(values); source_path = self.root / 'owned.pck'; source_path.write_bytes(raw)
        with source_path.open('rb', buffering=0) as source:
            index = registry.inspect(A.CODEC_ID, source, ARCHIVE_CONFIG, version='1.2.0')
            received, order = {}, []
            registry.read_members(A.CODEC_ID, source, index, tuple(member.key for member in index.members),
                lambda member, body: received.__setitem__(member.name, body), ARCHIVE_CONFIG,
                version='1.2.0', before_member=lambda member: order.append(member.key))
            self.assertEqual(received, dict(values)); self.assertEqual(order, [m.key for m in index.members])
            for ordinal, changes in enumerate(({}, {index.members[0].key: BytesIO(values[0][1])})):
                destination = self.root / ('noop-' + str(ordinal))
                with destination.open('xb', buffering=0) as output:
                    registry.rebuild(A.CODEC_ID, source, index, changes, output, ARCHIVE_CONFIG, version='1.2.0')
                self.assertEqual(destination.read_bytes(), raw)

    def test_public_batch_rejects_late_source_and_public_graph_mutations(self):
        raw, base = pck([('owned/a.ctex', ctex()), ('owned/opaque.bin', b'Owned')])
        for mutation in ('source', 'public'):
            registry = self.registry(); source = BytesIO(raw)
            config = {'variant': A.VARIANT, 'projection_suffixes': ['.bin', '.ctex']}
            index = registry.inspect(A.CODEC_ID, source, config, version='1.2.0'); mutated = [False]
            def receive(_member, _body):
                if mutated[0]: return
                mutated[0] = True
                if mutation == 'source':
                    position = source.tell(); source.seek(base); source.write(b'!'); source.seek(position)
                else: object.__setattr__(index.members[0], 'name', 'owned/forged.ctex')
            with self.subTest(mutation=mutation), self.assertRaises(GameAssetError):
                registry.read_members(A.CODEC_ID, source, index, tuple(m.key for m in index.members), receive, config, version='1.2.0')

    def test_public_SDK_config_capture_is_isolated_from_late_caller_mutation(self):
        values = [('owned/a.ctex', ctex()), ('owned/opaque.bin', b'Owned')]
        raw, _base = pck(values); registry = self.registry(); source = BytesIO(raw)
        config = {'variant': A.VARIANT, 'projection_suffixes': ['.bin', '.ctex']}
        index = registry.inspect(A.CODEC_ID, source, config, version='1.2.0'); received = {}
        def receive(member, body):
            received[member.name] = body
            config['projection_suffixes'] = ['.ctex']
        registry.read_members(A.CODEC_ID, source, index, tuple(m.key for m in index.members), receive, config, version='1.2.0')
        self.assertEqual(received, dict(values))

    def test_native_batch_rejects_mutation_of_its_direct_callback_config(self):
        raw, _base = pck([('owned/a.ctex', ctex()), ('owned/opaque.bin', b'Owned')])
        codec = GodotBatchArchiveCodec(); source = BytesIO(raw)
        config = {'variant': A.VARIANT, 'projection_suffixes': ['.bin', '.ctex']}
        index = codec.inspect(source, config)
        @contextmanager
        def output(_key):
            config['projection_suffixes'] = ['.ctex']
            with BytesIO() as buffer: yield buffer
        with self.assertRaises(GameAssetError):
            codec.read_members(source, index, tuple(m.key for m in index.members), output, config)

    def test_real_lazy_disabled_discovery_then_explicit_enable(self):
        manager, registry, settings = self.manager(False)
        raw, _base = pck([('owned/test.ctex', ctex())])
        self.assertIsNone(manager.records['vn_godot_container']['context'])
        with self.assertRaises(GameAssetError): registry.inspect(A.CODEC_ID, BytesIO(raw), ARCHIVE_CONFIG, version='1.2.0')
        self.assertIsNone(manager.records['vn_godot_container']['context'])
        settings['PLUGINS']['vn_godot_container']['enabled'] = True
        index = registry.inspect(A.CODEC_ID, BytesIO(raw), ARCHIVE_CONFIG, version='1.2.0')
        self.assertEqual(len(index.members), 1)
        self.assertIsNotNone(manager.records['vn_godot_container']['context'])

    def test_real_FileIO_workspace_mixed_two_edits_fresh_opaque_and_shared_delta(self):
        _manager, registry, _settings = self.manager(True)
        values = [('owned/box.ctex', ctex()), ('owned/manual.ctex', ctex(independent=True)),
            ('owned/mixed.ctex', ctex(independent=True, mixed=True)), ('owned/opaque.bin', b'Owned opaque data stays intact')]
        raw, _base = pck(values); path = self.root / 'owned.pck'; path.write_bytes(raw)
        def profile(body):
            return profile_from_dict({'profile_id': 'owned_godot:portable', 'version': '1.0.0',
                'name': 'Original synthetic Godot', 'engine': 'Owned', 'edition': 'Synthetic',
                'sources': [{'name': 'owned.pck', 'sha256': sha256(body).hexdigest(),
                    'archive': {'codec_id': A.CODEC_ID, 'version': '1.2.0', 'config': ARCHIVE_CONFIG},
                    'rules': [{'pattern': 'owned/*.ctex', 'kind': 'image',
                        'codec': {'codec_id': I.CODEC_ID, 'version': '1.0.0', 'config': I.CONFIG}}]}]})
        with path.open('rb', buffering=0) as source:
            workspace = W.create_workspace({'owned.pck': source}, profile(raw), self.root / 'work', registry,
                FormatRegistry(), context=CONTEXT, import_kinds=['image'], reserve_bytes=0)
        self.assertEqual(len(workspace.manifest['assets']), 3)
        baseline = {(asset['member_key'], frame['frame_id']): (workspace.root / frame['image_path']).read_bytes()
            for asset in workspace.manifest['assets'] for frame in asset['frames']}
        noop = W.export_workspace(workspace.root, self.root / 'noop', registry, FormatRegistry(), reserve_bytes=0)
        self.assertEqual((noop.root / 'owned.pck').read_bytes(), raw)
        replacements, wanted = {}, dict(baseline)
        for name, ordinal in (('owned/manual.ctex', 1), ('owned/mixed.ctex', 0)):
            asset = next(item for item in workspace.manifest['assets'] if item['member_name'] == name)
            frame = asset['frames'][ordinal]; replacement = edited(baseline[(asset['member_key'], frame['frame_id'])])
            replacements[frame['image_path']] = replacement; wanted[(asset['member_key'], frame['frame_id'])] = replacement
        result = W.export_workspace(workspace.root, self.root / 'changed', registry, FormatRegistry(), image_replacements=replacements, reserve_bytes=0)
        built = (result.root / 'owned.pck').read_bytes(); self.assertNotEqual(built, raw)
        with (result.root / 'owned.pck').open('rb', buffering=0) as source:
            fresh = W.create_workspace({'owned.pck': source}, profile(built), self.root / 'fresh', registry,
                FormatRegistry(), context=CONTEXT, import_kinds=['image'], reserve_bytes=0)
            index = registry.inspect(A.CODEC_ID, source, ARCHIVE_CONFIG, version='1.2.0')
            opaque = next(member for member in index.members if member.name == 'owned/opaque.bin')
            output = BytesIO(); registry.read_member(A.CODEC_ID, source, index, opaque.key, output, ARCHIVE_CONFIG, version='1.2.0')
            self.assertEqual(output.getvalue(), values[-1][1])
        actual = {(asset['member_key'], frame['frame_id']): (fresh.root / frame['image_path']).read_bytes()
            for asset in fresh.manifest['assets'] for frame in asset['frames']}
        self.assertEqual(actual.keys(), wanted.keys())
        for key in wanted: self.assertEqual(decode_png_rgba(actual[key]), decode_png_rgba(wanted[key]))
        patch_path, applied_path = self.root / 'shared.delta', self.root / 'applied.pck'
        with path.open('rb', buffering=0) as original, (result.root / 'owned.pck').open('rb', buffering=0) as changed:
            with patch_path.open('xb', buffering=0) as output:
                delta.encode(original, changed, output, original_size=len(raw), output_size=len(built))
        with path.open('rb', buffering=0) as original, patch_path.open('rb', buffering=0) as encoded:
            with applied_path.open('xb', buffering=0) as output:
                delta.decode(original, encoded, output, original_size=len(raw), output_size=len(built))
        self.assertEqual(applied_path.read_bytes(), built)
        self.assertEqual(path.read_bytes(), raw)


if __name__ == '__main__': unittest.main()
