"""Owned plain GMDv2 fixtures. No game text, keys, transforms or network."""
from dataclasses import replace
import json
from pathlib import Path
import random
import shutil
import struct
import tempfile
import unittest
from unittest.mock import patch

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugins.vn_mt_gmd.plugin import setup
from plugins.vn_mt_gmd import scenario
from plugins.vn_mt_gmd.scenario import PlainGmd2, VARIANT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.sdk import Cancellation, FormatError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

ROOT = Path(__file__).resolve().parents[1]
CONFIG = {'variant': VARIANT}


def fixture(values=None, *, labels=True):
    values = values if values is not None else ['Owned dialogue', '<Owned 42>Owned marked text<End>']
    name = b'Owned fixture'
    label_values = [f'owned-label-{index}'.encode('ascii') for index in range(len(values))] if labels else []
    pool, records = bytearray(), bytearray()
    for index, value in enumerate(label_values):
        records.extend(struct.pack('<iIIIqq', index, 0x10203040 + index, 0xfedcba00 + index,
                                   0x87654321, len(pool), 0))
        pool.extend(value + b'\0')
    buckets = bytearray(2048 if labels else 0)
    if labels:
        struct.pack_into('<q', buckets, 0, -1)
    text = b''.join((value.encode('utf-8') if type(value) is str else value) + b'\0' for value in values)
    header = struct.pack('<4sIIQiiiii', b'GMD\0', 0x10302, 1, 0x123456789abcdef0,
                         len(label_values), len(values), len(pool), len(text), len(name))
    return header + name + b'\0' + records + buckets + pool + text


class GmdTests(unittest.TestCase):
    def setUp(self):
        self.codec = PlainGmd2()
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No external requests')))
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No external sockets')))

    def parse(self, raw):
        return self.codec.parse(raw, CONFIG)

    def render(self, document, translations):
        return self.codec.render(document, translations, CONFIG)

    def test_stable_section_keys_and_conservative_editable_diagnostics(self):
        raw = fixture(['Owned plain', '', '<Owned 3>Owned text<End>', '<Only>', ' \t\r\n', '<Broken'])
        document = self.parse(raw)
        self.assertEqual([unit.key for unit in document.units], ['section-000000', 'section-000002'])
        self.assertEqual([unit.order for unit in document.units], [0, 2])
        self.assertEqual(len(document.state.spans), 6)
        self.assertEqual([value.code for value in document.diagnostics],
                         ['non_dialogue', 'non_dialogue', 'non_dialogue', 'unsupported_markup'])
        self.assertEqual(self.render(document, {}), raw)

    def test_identical_translations_are_exact_and_unused_metadata_survives_edits(self):
        raw = fixture()
        document = self.parse(raw)
        self.assertEqual(self.render(document, {unit.key: unit.source for unit in document.units}), raw)
        translated = 'Owned tłumaczenie 日本語\r\nMore owned text'
        output = self.render(document, {'section-000000': translated})
        reopened = self.parse(output)
        self.assertEqual(reopened.units[0].source, translated)
        self.assertEqual(reopened.units[1], document.units[1])
        self.assertEqual(output[:32], raw[:32])
        self.assertEqual(output[36:document.state.start], raw[36:document.state.start])
        self.assertEqual(output[document.state.start:], translated.encode() + b'\0' + raw[document.state.spans[1][1]:])
        self.assertEqual(struct.unpack_from('<i', output, 32)[0], len(output) - document.state.start)
        self.assertEqual([unit.key for unit in reopened.units], [unit.key for unit in document.units])

    def test_raw_controls_remain_byte_exact_and_cannot_be_added_removed_edited_or_reordered(self):
        raw = fixture()
        document = self.parse(raw)
        key = 'section-000001'
        translated = '<Owned 42>Owned new dialogue<End>'
        output = self.render(document, {key: translated})
        self.assertEqual(self.parse(output).units[1].source, translated)
        invalid = ['Owned text', '<Owned 43>Owned text<End>', '<End>Owned text<Owned 42>',
                   '<Owned 42>Owned text<End><New>', '<Owned 42><End>',
                   '<Owned 42>Owned <Broken<End>', '<Owned 42>Owned text<End>>']
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.render(document, {key: value})
        with self.assertRaises(FormatError):
            self.render(document, {'section-000000': 'Owned injection<New>'})

    def test_malformed_control_only_and_blank_sections_cannot_be_selected_for_translation(self):
        document = self.parse(fixture(['<Only>', '<>', '<   >', '<Nested<End>', '>', '', 'Owned visible']))
        self.assertEqual([unit.key for unit in document.units], ['section-000006'])
        for index in range(6):
            with self.assertRaises(FormatError):
                self.render(document, {f'section-{index:06d}': 'Cannot expose skipped section'})

    def test_explicit_empty_target_preserves_controls_physical_sections_and_later_keys_in_public_harness(self):
        raw = fixture(['Owned plain', '<Owned 42>Owned text<End>', 'Owned later dialogue'])
        document = self.parse(raw)
        context = PluginContext('vn_mt_gmd')
        setup(context)
        output = exercise(context, formats=[(self.codec.format_id, raw, CONFIG,
            {'section-000000': '', 'section-000001': ''})])[0]
        reopened = self.parse(output)
        self.assertEqual([(unit.key, unit.source, unit.order) for unit in reopened.units],
                         [('section-000002', 'Owned later dialogue', 2)])
        self.assertEqual(len(reopened.state.spans), 3)
        self.assertEqual(output[document.state.start:], b'\0<Owned 42><End>\0Owned later dialogue\0')
        self.assertEqual(output[:32], raw[:32])
        self.assertEqual(output[36:document.state.start], raw[36:document.state.start])
        self.assertEqual([diagnostic.code for diagnostic in reopened.diagnostics], ['non_dialogue', 'non_dialogue'])

    def test_already_plain_terminal_nul_utf8_and_exact_section_count_are_all_required(self):
        raw = fixture(['Owned one', 'Owned two'], labels=False)
        for value in (raw[:-1] + b'X', fixture([b'\xff\xfe']), fixture([b'Owned\x01binary']),
                      fixture([b'Owned\0extra section'])):
            with self.subTest(value=value[-30:]), self.assertRaises(FormatError):
                self.parse(value)
        # An owned transformed-looking block is refused without trying a key.
        transformed = bytearray(raw)
        document = self.parse(raw)
        for offset in range(document.state.start, len(transformed)):
            transformed[offset] ^= 0xa5
        with self.assertRaises(FormatError):
            self.parse(bytes(transformed))

    def test_other_versions_endianness_record_sizes_trailers_and_configs_are_rejected(self):
        raw = fixture()
        for offset, replacement in ((0, b'\0DMG'), (4, struct.pack('<I', 0x10201)),
                                    (36, struct.pack('<i', 0)), (20, struct.pack('<i', -1))):
            mutated = bytearray(raw)
            mutated[offset:offset + len(replacement)] = replacement
            with self.assertRaises(FormatError):
                self.parse(bytes(mutated))
        document = self.parse(raw)
        # Remove 12 bytes from each label and one half of the bucket block:
        # this belongs to another documented layout, never auto-detected here.
        entry_start = 40 + len(b'Owned fixture') + 1
        wrong_layout = raw[:entry_start + 40] + raw[entry_start + 64 + 1024:]
        for value in (wrong_layout, raw + b'\0', raw[:39], bytearray(raw)):
            with self.assertRaises(FormatError):
                self.parse(value)
        for config in ({}, {'variant': 'auto'}, CONFIG | {'encoding': 'guess'}):
            with self.assertRaises(FormatError):
                self.codec.parse(raw, config)
            with self.assertRaises(FormatError):
                self.codec.render(document, {}, config)

    def test_malicious_counts_labels_links_buckets_and_terminators_are_bounded(self):
        raw = fixture()
        entry_start = 40 + len(b'Owned fixture') + 1
        mutations = [(20, '<i', 100001), (24, '<i', 100001), (28, '<i', -1),
                     (32, '<i', 0x7fffffff), (36, '<i', 0x7fffffff),
                     (entry_start, '<i', 2), (entry_start + 32, '<i', 0),
                     (entry_start + 16, '<q', -1), (entry_start + 16, '<q', 0x7fffffffffffffff),
                     (entry_start + 24, '<q', 2), (entry_start + 64, '<q', 2)]
        for offset, fmt, value in mutations:
            changed = bytearray(raw)
            struct.pack_into(fmt, changed, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(FormatError):
                self.parse(bytes(changed))
        changed = raw.replace(b'owned-label-0\0owned-label-1\0', b'X' * 28)
        with self.assertRaises(FormatError):
            self.parse(changed)
        changed = bytearray(raw)
        changed[entry_start - 1] = 88
        with self.assertRaises(FormatError):
            self.parse(bytes(changed))

    def test_snapshot_identity_units_diagnostics_and_private_state_cannot_be_forged(self):
        document = self.parse(fixture())
        mutations = [replace(document, format_id='foreign:format'), replace(document, units=()),
                     replace(document, api_version=2), replace(document, state=None),
                     replace(document, state=replace(document.state, start=0)),
                     replace(document, diagnostics=tuple([None]))]
        for mutated in mutations:
            with self.assertRaises(FormatError):
                self.render(mutated, {})
        with self.assertRaises(FormatError):
            self.render(document, {'foreign': 'Owned value'})
        with self.assertRaises(FormatError):
            self.render(document, None)

    def test_replacement_encoding_per_section_and_total_budgets_are_enforced(self):
        raw = fixture(['Owned'], labels=False)
        document = self.parse(raw)
        for value in (None, '\0', '\ud800', 'Owned\x01binary', ' '):
            with self.subTest(value=repr(value)), self.assertRaises(FormatError):
                self.render(document, {'section-000000': value})
        with patch.object(scenario, 'MAX_UNIT_BYTES', 8):
            with self.assertRaises(FormatError):
                self.render(document, {'section-000000': 'Owned value much longer'})
            with self.assertRaises(FormatError):
                self.parse(fixture(['Owned section longer than eight bytes']))
        with patch.object(scenario, 'MAX_BYTES', len(raw) + 4):
            with self.assertRaises(FormatError):
                self.render(document, {'section-000000': 'Owned much longer replacement'})
            with self.assertRaises(FormatError):
                self.parse(raw + b'X' * 5)

    def test_cancellation_is_checked_before_and_during_parse_and_render(self):
        raw = fixture()
        document = self.parse(raw)
        stopped = PlainGmd2(Cancellation(lambda: True))
        with self.assertRaises(PluginError):
            stopped.parse(raw, CONFIG)
        with self.assertRaises(PluginError):
            stopped.render(document, {}, CONFIG)
        checks = [0]
        def stop_during_work():
            checks[0] += 1
            return checks[0] > 8
        with self.assertRaises(PluginError):
            PlainGmd2(Cancellation(stop_during_work)).parse(raw, CONFIG)
        self.assertGreater(checks[0], 8)

    def test_lazy_plugin_is_disabled_and_registers_only_the_plain_format(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(ROOT / 'plugins/engines/vn_mt_gmd', root / 'vn_mt_gmd', ignore=shutil.ignore_patterns('__pycache__'))
            config = {'PLUGINS': {}}
            manager = PluginManager(root, config_getter=lambda: config)
            self.addCleanup(manager.shutdown)
            self.assertEqual(manager.discovery_errors, [])
            registry = FormatRegistry()
            manager.register_formats(registry)
            raw = fixture()
            with self.assertRaises(FormatError):
                registry.parse(self.codec.format_id, raw, CONFIG)
            config['PLUGINS']['vn_mt_gmd'] = {'enabled': True}
            document = registry.parse(self.codec.format_id, raw, CONFIG)
            self.assertEqual(registry.render(document, {unit.key: unit.source for unit in document.units}, CONFIG), raw)
            manifest = json.loads((root / 'vn_mt_gmd/plugin.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['capabilities'], ['formats', 'archive_codecs'])
            self.assertEqual(manifest['archive_codecs'], ['vn_mt_gmd:loose'])
            self.assertNotIn('game_profiles', manifest)

    def test_deterministic_malformed_inputs_never_escape_controlled_errors(self):
        raw = fixture()
        generator = random.Random(77102026)
        for _ in range(180):
            mutated = bytearray(raw)
            for _ in range(generator.randint(1, 3)):
                mutated[generator.randrange(len(mutated))] ^= generator.randrange(1, 256)
            try:
                document = self.parse(bytes(mutated))
                self.assertEqual(self.render(document, {}), mutated)
            except FormatError:
                pass

    def test_data_only_profile_is_exactly_the_fingerprinted_loose_file_scope(self):
        folder = plugin_path(ROOT / 'plugins', 'profile_gaa_ui')
        manifest = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['capabilities'], ['game_profiles'])
        self.assertEqual(manifest['min_sdk'], '2.20.0')
        self.assertFalse(manifest['enabled_by_default'])
        self.assertNotIn('entrypoint', manifest)
        self.assertFalse((folder / 'plugin.py').exists())
        profiles = read_profile_bundle(folder, manifest)
        self.assertEqual(len(profiles), 1)
        profile = profiles[0]
        self.assertEqual(profile.profile_id, 'profile_gaa_ui:loose-gmd-build-11420760')
        self.assertIsNone(profile.vndb_id)
        self.assertEqual(len(profile.sources), 121)
        for source in profile.sources:
            self.assertTrue(source.name.startswith('nativeDX11x64/'))
            self.assertTrue(source.name.endswith('.gmd'))
            self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
            self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_mt_gmd:loose', '1.0.0'))
            self.assertEqual(dict(source.archive.config), {'member_name': source.name.rsplit('/', 1)[-1]})
            self.assertEqual(len(source.rules), 1)
            rule = source.rules[0]
            self.assertEqual(rule.kind, 'dialogue')
            self.assertEqual(rule.pattern, source.archive.config['member_name'])
            self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_mt_gmd:plain', '1.0.0'))
            self.assertEqual(dict(rule.codec.config), CONFIG)
        catalog = read_profile_catalog({'path': folder, 'manifest': manifest})
        header = catalog[profile.profile_id]
        for key in ('version', 'name', 'engine', 'edition'):
            self.assertEqual(header[key], getattr(profile, key))
        self.assertEqual((header['platform'], header['distribution']), ('windows', 'unknown'))


if __name__ == '__main__':
    unittest.main()
