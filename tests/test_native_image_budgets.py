"""Shared image admission remains separate from scripts and decoder scratch."""
from io import BytesIO
from hashlib import sha256
import struct
import unittest
from unittest.mock import patch

from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets import contracts, raster, registry as registry_module, workspace
from scriptneko.sdk import (ArchiveIndex, ArchiveMember, CodecRef, GameAssetError,
                            GameAssetRule, GameProfile, GameSource, ImageDocument,
                            ImageFrame, NativePackageContext, profile_to_dict)
from tests.test_game_asset_sdk import Images, png


class AdmissionArchive:
    codec_id, version, api_version, can_write = 'budget:archive', '1.0.0', 1, True

    def inspect(self, source, config):
        return ArchiveIndex(self.codec_id, (ArchiveMember('0', 'member.bin', config['logical_bytes']),))

    def read_member(self, *args):
        raise AssertionError('Metadata admission must precede extraction')

    def rebuild(self, *args):
        raise AssertionError('Metadata admission must not allocate an export')


class NativeImageBudgetTests(unittest.TestCase):
    def test_shared_native_byte_boundary_and_registry_admission(self):
        self.assertEqual(contracts.MAX_IMAGE_BYTES, 128 * 1024**2)
        self.assertEqual(raster.MAX_BYTES, contracts.MAX_IMAGE_BYTES)
        registry = GameAssetRegistry()
        codec = Images()
        registry.register_image_codec(codec)
        # This is the actual 128 MiB byte boundary, with a tiny frame. It does
        # not allocate a large bitmap or exercise an engine-specific decoder.
        raw = bytes(contracts.MAX_IMAGE_BYTES)
        document = registry.decode(codec.codec_id, raw)
        self.assertIs(document.raw, raw)
        self.assertIs(registry.encode(document, {}), raw)
        # Scale the bound for +1 and output checks, avoiding another 128 MiB
        # allocation while retaining the exact generic admission branches.
        frame = ImageFrame('0', png(), 2, 2)
        with patch.object(contracts, 'MAX_IMAGE_BYTES', 8):
            ImageDocument(codec.codec_id, bytes(8), (frame,))
            with self.assertRaises(GameAssetError):
                ImageDocument(codec.codec_id, bytes(9), (frame,))
        with patch.object(registry_module, 'MAX_IMAGE_BYTES', 8):
            with self.assertRaises(GameAssetError):
                registry.decode(codec.codec_id, bytes(9))
            with patch.object(codec, 'encode', return_value=bytes(9)):
                with self.assertRaises(GameAssetError):
                    registry.encode(document, {'0': png()})

    def test_document_collection_pixels_expand_without_raising_frame_or_retained_png_limits(self):
        self.assertEqual(contracts.MAX_DOCUMENT_PIXELS, 128000000)
        self.assertEqual(contracts.MAX_IMAGE_PIXELS, 16000000)
        self.assertEqual(contracts.MAX_PNG_BYTES, 32 * 1024**2)
        # Header-only envelopes prove admission before any bitmap allocation.
        header = png()[:16] + struct.pack('>II', 4000, 4000) + png()[24:]
        frames = tuple(ImageFrame(str(i), header, 4000, 4000) for i in range(9))
        ImageDocument('budget:image', b'native', frames[:8])
        with self.assertRaises(GameAssetError):
            ImageDocument('budget:image', b'native', frames)
        with self.assertRaises(GameAssetError):
            ImageFrame('oversized', header[:16] + struct.pack('>II', 4000, 4001) + header[24:], 4000, 4001)
        self.assertEqual(raster.MAX_ATLAS_PIXELS, 64000000)
        with self.assertRaises(GameAssetError):
            raster._atlas_layout(8000, 8001)
        self.assertEqual((workspace._DECODE_WORKERS, workspace._DECODE_RAW_BUDGET), (4, 128 * 1024**2))
        self.assertEqual(raster.MAX_VIEW_BYTES, 256 * 1024**2)
        self.assertEqual(raster.MAX_METADATA_BYTES, 64 * 1024**2)
        self.assertEqual(raster.MAX_PNG_CHUNKS, 16384)

    def test_workspace_metadata_has_distinct_image_and_dialogue_boundaries(self):
        registry = GameAssetRegistry()
        registry.register_archive_codec(AdmissionArchive())
        registry.register_image_codec(Images())
        context = NativePackageContext('ja', 'en')
        for kind, maximum in (('image', 128 * 1024**2), ('dialogue', 64 * 1024**2)):
            for length in (maximum, maximum + 1):
                with self.subTest(kind=kind, length=length):
                    reference = CodecRef('fixture:img' if kind == 'image' else 'budget:text', '1.0.0')
                    profile = GameProfile('budget:project', '1.0.0', 'Generated', 'Engine', 'Edition', (
                        GameSource('input.bin', CodecRef('budget:archive', '1.0.0', {'logical_bytes': length}),
                                   (GameAssetRule('*.bin', kind, reference),)),))
                    if length <= maximum:
                        result = workspace.inspect_sources({'input.bin': BytesIO(b'header')}, profile, registry, context=context)
                        self.assertEqual(result.sources[0].bindings[0][0].size, length)
                    else:
                        with self.assertRaises(GameAssetError) as error:
                            workspace.inspect_sources({'input.bin': BytesIO(b'header')}, profile, registry, context=context)
                        self.assertEqual(error.exception.code, 'limit')
                        self.assertIn(str(maximum // 1024**2), str(error.exception))

    def test_workspace_lineage_has_the_same_native_and_collection_budgets(self):
        name, key = 'input.bin', '0'
        source_id = sha256(name.encode()).hexdigest()[:16]
        asset_id = sha256((name + '\0' + key).encode()).hexdigest()[:32]
        for kind, maximum in (('image', 128 * 1024**2), ('dialogue', 64 * 1024**2)):
            reference = CodecRef('budget:image' if kind == 'image' else 'budget:text', '1.0.0')
            profile = GameProfile('budget:project', '1.0.0', 'Generated', 'Engine', 'Edition', (
                GameSource(name, CodecRef('budget:archive', '1.0.0'), (GameAssetRule('*.bin', kind, reference),)),))
            asset = dict(asset_id=asset_id, source_name=name, member_key=key, member_name='member.bin',
                         native_sha256='0' * 64, native_size=maximum, kind=kind, codec=workspace._reference(reference))
            if kind == 'dialogue':
                asset.update(document_path=f'documents/{source_id}/member.bin', units=1)
            else:
                asset['frames'] = [dict(frame_id=str(i), width=4000, height=4000, png_sha256='0' * 64,
                    image_path=f'images/{source_id}/{asset_id}/' + sha256(str(i).encode()).hexdigest()[:16] + '.png') for i in range(8)]
            manifest = dict(api_version=2, workspace_id='0' * 32, profile=profile_to_dict(profile),
                            native_export_supported=True, native_context=dict(source_locale='ja', target_locale='en'),
                            sources=[dict(name=name, original_path=f'originals/{source_id}.bin', sha256='0' * 64,
                                          size=1, archive=workspace._reference(profile.sources[0].archive))], assets=[asset])
            workspace.validate_workspace_manifest(manifest)
            asset['native_size'] += 1
            with self.assertRaises(GameAssetError):
                workspace.validate_workspace_manifest(manifest)
            asset['native_size'] = maximum
            if kind == 'image':
                asset['frames'].append(dict(frame_id='8', width=1, height=1, png_sha256='0' * 64,
                    image_path=f'images/{source_id}/{asset_id}/' + sha256(b'8').hexdigest()[:16] + '.png'))
                with self.assertRaises(GameAssetError):
                    workspace.validate_workspace_manifest(manifest)

    def test_retained_png_limit_stays_256_mib_without_allocating_repeated_bitmaps(self):
        header = png()
        encoded = header + bytes(32 * 1024**2 - len(header))
        frames = tuple(ImageFrame(str(i), encoded, 2, 2) for i in range(9))
        ImageDocument('budget:image', b'native', frames[:8])
        with self.assertRaises(GameAssetError):
            ImageDocument('budget:image', b'native', frames)


if __name__ == '__main__':
    unittest.main()
