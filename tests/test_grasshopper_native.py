"""Synthetic locale, duplicate-row and Unity5 texture regression fixtures."""
import json
import struct
import unittest

from plugins.vn_unity_container.grasshopper_message import (
    GrasshopperMessageTable, SilverCaseMessageTable, VARIANT, decode_native, locale_envelope)
from plugins.vn_unity_container.coffee2_stream_package import TextRecord
from plugins.vn_unity_container.ward_resource_package import WardResourcePackage
from plugins.vn_unity_container.grasshopper_native import GrasshopperScenePackage, GrasshopperWardScenePackage
from plugins.vn_unity_container.grasshopper_texture import GrasshopperRaw
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, encode_rgba_png


FMT = {'variant': VARIANT, 'table': 'MessageDic'}


def native_text(body):
    result = struct.pack('<I', 5) + b'Owned' + b'\0' * 3
    raw = body.encode('utf-8')
    return result + struct.pack('<I', len(raw)) + raw + bytes(-len(raw) % 4) + bytes(4)


def row(english, japanese='日本語', name='OW\r\nNED'):
    return json.dumps({'chrName': name, 'messageEN': english, 'messageJP': japanese, 'seList': []}, ensure_ascii=False)


class GrasshopperTests(unittest.TestCase):
    def test_locale_and_duplicate_rewrites_preserve_alternate_language(self):
        own = row('English\\k')
        before = '{"MessageDic":{"same":'+own+',"conflict":'+row('One')+',"same":'+own+',"conflict":'+row('Two')+'}, "other":true}'
        codec = GrasshopperMessageTable()
        native = native_text(before)
        en, ja = locale_envelope('en'), locale_envelope('ja')
        original = codec.parse(en + native, FMT)
        unit, = original.units
        self.assertEqual((unit.key, unit.source, unit.speaker), ('message-same', 'English\\k', 'OWNED'))
        self.assertEqual(len(original.state[0].occurrences), 2)
        with self.assertRaisesRegex(FormatError, 'control'):
            codec.render(original, {unit.key: 'new'}, FMT)
        out = codec.render(original, {unit.key: 'Żółw\\k'}, FMT)
        self.assertEqual(decode_native(out[len(en):]).text, before.replace('English\\\\k','Żółw\\\\k'))
        self.assertEqual(codec.parse(ja + out[len(en):], FMT).units, codec.parse(ja + native, FMT).units)
        self.assertEqual(codec.parse(out, FMT).units[0].source, 'Żółw\\k')
        with self.assertRaises(FormatError):
            codec.parse(native, FMT)

    def test_silver_case_edits_only_last_conflicting_row(self):
        first, last = row('Earlier'), row('Later')
        raw = locale_envelope('en') + native_text('{"dic":{"entry":'+first+',"entry":'+last+'}}')
        config = {'variant': VARIANT, 'table': 'dic'}
        self.assertFalse(GrasshopperMessageTable().parse(raw, config).units)
        codec = SilverCaseMessageTable()
        document = codec.parse(raw, config)
        unit, = document.units
        self.assertEqual((unit.source, unit.speaker), ('Later', 'OWNED'))
        edited = codec.render(document, {unit.key: 'New translation'}, config)
        native = decode_native(edited[len(locale_envelope('en')):])
        self.assertIn(first, native.text)
        self.assertEqual(codec.parse(edited, config).units[0].source, 'New translation')

    def test_ward_package_rejects_changes_to_other_language_and_metadata(self):
        package = WardResourcePackage()
        original = native_text('{"MessageDic":{"entry":'+row('English')+'}}')
        decoded = decode_native(original)
        envelope = locale_envelope('en')
        entry = TextRecord('resources.assets', 0, decoded.prefix, decoded.bom, envelope)
        package.validate_text_replacement(entry, original,
            native_text('{"MessageDic":{"entry":'+row('New text')+'}}'))
        for forbidden in (row('English', japanese='改変'), row('English', name='Other speaker')):
            with self.assertRaises(GameAssetError):
                package.validate_text_replacement(entry, original,
                    native_text('{"MessageDic":{"entry":'+forbidden+'}}'))

    def test_grasshopper_scene_package_revisions_require_matching_sidecar(self):
        silver = GrasshopperScenePackage()
        ward = GrasshopperWardScenePackage()
        file = 'Game_Data/sharedassets1.assets'
        config = {'asset_file':file, 'resource_files':[file+'.resS'], 'text_members':[],
                  'unity_version':'5.4.1p4', 'variant':silver.variant}
        silver.validate_config(config)
        with self.assertRaises(GameAssetError):
            ward.validate_config(config)
        ward_config = dict(config, unity_version='5.6.4p4', variant=ward.variant)
        ward.validate_config(ward_config)
        with self.assertRaises(GameAssetError):
            silver.validate_config(ward_config)
        with self.assertRaises(GameAssetError):
            ward.validate_config(dict(ward_config, resource_files=['Game_Data/sharedassets2.assets.resS']))

    def test_inline_unity54_keeps_native_mip_and_empty_stream_suffix(self):
        codec = GrasshopperRaw()
        cfg = {'variant': codec.variant, 'unity_version': '5.4.1p4'}
        name = struct.pack('<I', 5) + b'Owned' + b'\0' * 3
        image = bytes((1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12))
        metadata = struct.pack('<5i', 2, 2, 12, 3, 1) + bytes((0, 1, 0, 0))
        metadata += struct.pack('<2i', 1, 2) + bytes(24) + struct.pack('<I', 12)
        raw = name + metadata + image + bytes(12)
        doc = codec.decode(raw, cfg)
        frame, = doc.frames
        width, height, rgba = decode_png_rgba(frame.png)
        self.assertEqual((width, height, rgba[:4]), (2, 2, b'\x07\x08\x09\xff'))
        target = b'\x27' + rgba[1:]
        edited = codec.encode(doc, {frame.frame_id: encode_rgba_png(2, 2, target)}, cfg)
        self.assertEqual(edited[:len(name+metadata)], name+metadata)
        self.assertEqual(edited[-12:], bytes(12))
        self.assertEqual(decode_png_rgba(codec.decode(edited, cfg).frames[0].png)[2], target)
        with self.assertRaisesRegex(GameAssetError, 'suffix'):
            codec.decode(raw[:-1] + b'\x01', cfg)
