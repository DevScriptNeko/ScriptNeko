# SPDX-License-Identifier: GPL-3.0-only
"""Owned protocol2 fixtures and real complete-pair host; no source evaluation."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO, TextIOWrapper
import json
from pathlib import Path
import tempfile
from types import MappingProxyType
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_renpy_container import paired_source as P
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals, _frame
from plugins.vn_renpy_container.plugin import setup
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GamePackage, GameProfile,
    NativeFile, NativePackageContext, PluginContext, profile_to_dict)
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.formats import FormatRegistry
from scriptneko.game_patches import delta
import test_rewrite_rpyc as F

CONTEXT = NativePackageContext('en', 'pl')
CONFIG = {'variant': P.VARIANT, 'compiled_file': 'game/owned.rpyc', 'source_file': 'game/owned.rpy'}
SOURCE = b'# Owned dependency; never execute.\r\nlabel owned:\r\n    "Owned source fixture"\r\n'
DIALECT = {'variant': P.DIALECT}


def fixture(source=SOURCE, **kwargs):
    raw = F.fixture([F.say(F.text('Owned speech')), F.say(F.text('Owned later'))], variant=P.DIALECT, **kwargs)
    return {CONFIG['compiled_file']: raw[:-16] + P.normalized_source_md5(source), CONFIG['source_file']: source}


def streams(raw):
    return {name: BytesIO(value) for name, value in raw.items()}


def profile(raw):
    return GameProfile('owned_pair:edition', '1.0.0', 'Owned pair', 'Owned', 'Synthetic only', (
        GamePackage(CONFIG['compiled_file'], CodecRef(P.CID, '1.0.0', CONFIG),
            tuple(NativeFile(name, sha256(raw[name]).hexdigest()) for name in raw),
            (GameAssetRule(CONFIG['compiled_file'], 'dialogue', CodecRef('vn_renpy_container:rpyc', '1.0.0', DIALECT)),
             GameAssetRule(CONFIG['source_file'], 'passthrough'))),))


def registries():
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_package_codec(P.PairedRpycSourceCodec())
    formats.register(CompiledRpycLiterals())
    return assets, formats


class PairTests(unittest.TestCase):
    def setUp(self):
        self.codec = P.PairedRpycSourceCodec()
        self.raw = fixture(); self.inputs = streams(self.raw)

    def inspect(self):
        return self.codec.inspect(self.inputs, CONFIG, context=CONTEXT)

    def test_normalized_loader_md5_matches_public_UTF8_universal_newlines_without_BOM_or_NFC_removal(self):
        for raw in (b'', b'a\r\nb\rc\nd', b'\xef\xbb\xbfOwned\r\n', 'e\u0301\r\n\u00e9'.encode()):
            with TextIOWrapper(BytesIO(raw), encoding='utf-8', newline=None) as stream:
                expected = P.md5(stream.read().encode('utf-8'), usedforsecurity=False).digest()
            self.assertEqual(P.normalized_source_md5(raw), expected)
        self.assertNotEqual(P.normalized_source_md5(b'\xef\xbb\xbfOwned'), P.normalized_source_md5(b'Owned'))
        self.assertNotEqual(P.normalized_source_md5('e\u0301'.encode()), P.normalized_source_md5('\u00e9'.encode()))
        for raw in (b'\xff', bytearray(b'Owned')):
            with self.assertRaises(GameAssetError): P.normalized_source_md5(raw)

    def test_exact_registration_schema_and_configuration_do_not_widen_old_dialects(self):
        context = PluginContext('vn_renpy_container')
        setup(context)
        self.assertIn(P.CID, context.package_codecs)
        self.assertIs(type(context.package_codecs[P.CID]), P.PairedRpycSourceCodec)
        manifest = json.loads(Path(P.__file__).with_name('plugin.json').read_bytes())
        self.assertEqual(set(manifest['package_codecs']), set(context.package_codecs))
        for change in ({'variant': 'unknown'}, {'source_file': 'game/other.rpy'}, {'compiled_file': '../owned.rpyc'},
                       {'extra': 'unknown'}, {'source_file': 'game/owned.rpym'}):
            with self.subTest(change=change), self.assertRaises(GameAssetError):
                self.codec.validate_config(CONFIG | change)
        class Equal:
            def __eq__(self, _): raise AssertionError('Must require exact strings')
        with self.assertRaises(GameAssetError): self.codec.validate_config(CONFIG | {'variant': Equal()})

    def test_both_members_public_read_and_native_empty_equal_rebuild_preserve_every_byte(self):
        index = self.inspect()
        self.assertEqual([row.key for row in index.members], ['compiled', 'source'])
        for role, name in (('compiled', CONFIG['compiled_file']), ('source', CONFIG['source_file'])):
            output = BytesIO(); self.codec.read_member(self.inputs, index, role, output, CONFIG, context=CONTEXT)
            self.assertEqual(output.getvalue(), self.raw[name])
        for replacements in ({}, {'compiled': BytesIO(self.raw[CONFIG['compiled_file']])}):
            outputs = {name: BytesIO() for name in self.raw}
            self.codec.rebuild(self.inputs, index, replacements, outputs, CONFIG, context=CONTEXT)
            self.assertEqual({name: stream.getvalue() for name, stream in outputs.items()}, self.raw)

    def test_longer_empty_unicode_edits_preserve_inactive_metadata_digest_source_and_unselected_units(self):
        index = self.inspect(); adapter = CompiledRpycLiterals()
        baseline = self.raw[CONFIG['compiled_file']]; document = adapter.parse(baseline, DIALECT)
        for target in ('Owned substantially longer Ś日本語', '', '   '):
            wanted = adapter.render(document, {document.units[0].key: target}, DIALECT)
            outputs = {name: BytesIO() for name in self.raw}
            self.codec.rebuild(self.inputs, index, {'compiled': BytesIO(wanted)}, outputs, CONFIG, context=CONTEXT)
            actual = outputs[CONFIG['compiled_file']].getvalue()
            self.assertEqual(actual, wanted)
            self.assertEqual(outputs[CONFIG['source_file']].getvalue(), SOURCE)
            self.assertEqual(actual[-16:], baseline[-16:])
            self.assertEqual(_frame(actual, P.DIALECT).inactive, _frame(baseline, P.DIALECT).inactive)
            self.assertEqual(next(unit for unit in adapter.parse(actual, DIALECT).units
                if unit.key == document.units[1].key), document.units[1])

    def test_exact_statement_start_pair_preserves_character_and_old_config_stays_read_only(self):
        speech = F.say(F.text('Owned spoken [name]'), who='witness', memo=b'q\x01',
                       tail=(('statement_start', b'h\x01'),))
        menu = F.record('Menu', [('statement_start', b'h\x01'), ('items', F.sequence([]))])
        old = F.fixture([speech, menu], variant=P.DIALECT)
        original = old[:-16] + P.normalized_source_md5(SOURCE)
        values = self.raw | {CONFIG['compiled_file']: original}
        config = CONFIG | {'variant': P.START_VARIANT}
        adapter = CompiledRpycLiterals()
        dialect = {'variant': P.DIALECTS[P.START_VARIANT]}
        baseline = adapter.parse(original, DIALECT)
        self.assertFalse(baseline.state.spans[0].editable)
        current = adapter.parse(original, dialect)
        self.assertTrue(current.state.spans[0].editable)
        changed = adapter.render(current, {current.units[0].key: 'Edited spoken [name]'}, dialect)
        output = {name: BytesIO() for name in values}
        current_index = self.codec.inspect(streams(values), config, context=CONTEXT)
        self.codec.rebuild(streams(values), current_index, {'compiled': BytesIO(changed)}, output, config,
                           context=CONTEXT)
        final = adapter.parse(output[CONFIG['compiled_file']].getvalue(), dialect)
        self.assertEqual((final.units[0].source, final.units[0].speaker), ('Edited spoken [name]', 'witness'))
        self.assertEqual(output[CONFIG['source_file']].getvalue(), SOURCE)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(streams(values), current_index, {}, {name: BytesIO() for name in values},
                               CONFIG, context=CONTEXT)

    def test_statement_start_allowlist_keeps_other_opaque_edges(self):
        speech = F.say(F.text('Owned spoken [name]'), memo=b'q\x01',
                       tail=(('statement_start', b'h\x01'),))
        menu = F.record('Menu', [('statement_start', b'h\x01'), ('items', F.sequence([]))])
        opaque = F.record('Python', [('code', b'h\x01')])
        raw = F.fixture([speech, menu, opaque], variant=P.DIALECT)
        current = CompiledRpycLiterals().parse(raw, {'variant': P.DIALECTS[P.START_VARIANT]})
        self.assertFalse(current.state.spans[0].editable)

    def test_mismatched_counterpart_and_locked_or_wrong_metadata_refuse(self):
        for raw, expected in ((self.raw | {CONFIG['source_file']: SOURCE + b'# changed'}, 'source_digest'),
                              (fixture(key='locked'), 'locked'), (fixture(version=5003001), 'script_version')):
            with self.subTest(expected=expected), self.assertRaises(GameAssetError) as caught:
                self.codec.inspect(streams(raw), CONFIG, context=CONTEXT)
            self.assertEqual(caught.exception.code, expected)

    def test_equal_normalized_checksum_does_not_authorize_changed_physical_source_bytes(self):
        index = self.inspect()
        other = SOURCE.replace(b'\r\n', b'\n')
        self.assertEqual(P.normalized_source_md5(SOURCE), P.normalized_source_md5(other))
        with self.assertRaises(GameAssetError) as caught:
            self.codec.read_member(streams(self.raw | {CONFIG['source_file']: other}), index, 'compiled', BytesIO(), CONFIG, context=CONTEXT)
        self.assertEqual(caught.exception.code, 'conflict')

    def test_source_replacement_and_opaque_compiled_changes_cannot_reach_outputs(self):
        index = self.inspect()
        alternate = F.fixture([F.say(F.text('Owned speech')), F.say(F.text('Owned later'))],
            variant=P.DIALECT, inactive=zlib.compress(F.payload([F.say(F.text('Changed inactive'))])))
        alternate = alternate[:-16] + P.normalized_source_md5(SOURCE)
        for changes, code in (({'source': BytesIO(SOURCE)}, 'read_only'),
                              ({'compiled': BytesIO(alternate)}, 'opaque_change'),
                              ({'compiled': BytesIO(self.raw[CONFIG['compiled_file']][:-16] + bytes(16))}, 'source_digest')):
            outputs = {name: BytesIO() for name in self.raw}
            with self.subTest(code=code), self.assertRaises(GameAssetError) as caught:
                self.codec.rebuild(self.inputs, index, changes, outputs, CONFIG, context=CONTEXT)
            self.assertEqual(caught.exception.code, code)
            self.assertTrue(all(not stream.getvalue() for stream in outputs.values()))

    def test_snapshot_missing_member_state_and_lookup_forgery_are_typed(self):
        for mode in ('missing', 'member', 'lookup'):
            index = self.inspect()
            if mode == 'missing': object.__delattr__(index.state, 'source_md5')
            elif mode == 'member': object.__setattr__(index.members[0], 'name', 'forged')
            else: object.__setattr__(index, '_members_by_key', MappingProxyType({'compiled': index.members[1], 'source': index.members[0]}))
            with self.subTest(mode=mode), self.assertRaises(GameAssetError) as caught:
                self.codec.read_member(self.inputs, index, 'compiled', BytesIO(), CONFIG, context=CONTEXT)
            self.assertEqual(caught.exception.code, 'index')

    def test_mapping_and_late_output_callbacks_cannot_mutate_snapshot_successfully(self):
        index = self.inspect()
        class Hostile(Mapping):
            def __len__(self): return 3
            def __iter__(self): return iter(CONFIG)
            def __getitem__(self, key): return CONFIG[key]
            def items(self):
                object.__delattr__(index.state, 'source_md5')
                return CONFIG.items()
        with self.assertRaises(GameAssetError) as caught:
            self.codec.read_member(self.inputs, index, 'compiled', BytesIO(), Hostile(), context=CONTEXT)
        self.assertEqual(caught.exception.code, 'index')
        index = self.inspect()
        class Output(BytesIO):
            def write(self, raw):
                result = super().write(raw)
                object.__setattr__(index.state, 'compiled_bytes', 1)
                return result
        with self.assertRaises(GameAssetError) as caught:
            self.codec.read_member(self.inputs, index, 'compiled', Output(), CONFIG, context=CONTEXT)
        self.assertEqual(caught.exception.code, 'index')

    def test_tracked_ranges_ignore_cursor_callbacks_and_detect_source_mutation(self):
        raw = fixture(b'#' + b'X' * 150000 + b'\r\n')
        inputs = streams(raw); codec = self.codec
        index = codec.inspect(inputs, CONFIG, context=CONTEXT)
        class CursorOutput(BytesIO):
            def write(self, value):
                result = super().write(value)
                for stream in inputs.values(): stream.seek(0)
                return result
        output = CursorOutput(); codec.read_member(inputs, index, 'source', output, CONFIG, context=CONTEXT)
        self.assertEqual(output.getvalue(), raw[CONFIG['source_file']])
        class ChangedOutput(BytesIO):
            def write(self, value):
                result = super().write(value)
                inputs[CONFIG['source_file']].seek(10); inputs[CONFIG['source_file']].write(b'Y')
                return result
        with self.assertRaises(GameAssetError) as caught:
            codec.read_member(inputs, index, 'compiled', ChangedOutput(), CONFIG, context=CONTEXT)
        self.assertEqual(caught.exception.code, 'conflict')

    def test_aliases_bounds_and_cancellation_refuse_without_native_success(self):
        with tempfile.TemporaryDirectory(prefix='owned-pair-alias-') as temporary:
            path = Path(temporary) / 'owned'; path.write_bytes(self.raw[CONFIG['compiled_file']])
            before = path.read_bytes()
            with path.open('rb') as first, path.open('rb') as second:
                with self.assertRaises(GameAssetError) as caught:
                    self.codec.inspect({CONFIG['compiled_file']: first, CONFIG['source_file']: second}, CONFIG, context=CONTEXT)
                self.assertEqual(caught.exception.code, 'stream')
            self.assertEqual(path.read_bytes(), before)
        with patch.object(P, 'MAX_SOURCE', 1), self.assertRaises(GameAssetError):
            self.codec.inspect(self.inputs, CONFIG, context=CONTEXT)
        class Stop:
            def check(self): raise InterruptedError('Owned cancellation')
        with self.assertRaises(InterruptedError):
            P.PairedRpycSourceCodec(Stop()).inspect(self.inputs, CONFIG, context=CONTEXT)

    def test_partial_pair_and_foreign_recipient_SHA_fail_before_package_reads(self):
        assets, formats = registries()
        class Poison(BytesIO):
            def read(self, *args): raise AssertionError('No read before complete-group admission')
        with tempfile.TemporaryDirectory(prefix='owned-pair-preflight-') as temporary:
            root = Path(temporary)
            with self.assertRaises(GameAssetError) as caught:
                create_workspace({CONFIG['compiled_file']: Poison()}, profile(self.raw), root / 'partial', assets, formats,
                    context=CONTEXT, selected_sources=[CONFIG['compiled_file']], reserve_bytes=0)
            self.assertEqual(caught.exception.code, 'package_incomplete')
            variant = self.raw | {CONFIG['source_file']: SOURCE.replace(b'\r\n', b'\n')}
            with patch.object(P.PairedRpycSourceCodec, 'inspect', side_effect=AssertionError('No package read before sourceSHA')):
                with self.assertRaises(GameAssetError) as caught:
                    create_workspace(streams(variant), profile(self.raw), root / 'wrong', assets, formats, context=CONTEXT, reserve_bytes=0)
                self.assertEqual(caught.exception.code, 'source_fingerprint')

    def test_actual_FileIO_pair_host_noop_edit_fresh_and_both_shared_deltas(self):
        assets, formats = registries()
        with tempfile.TemporaryDirectory(prefix='owned-pair-host-') as temporary:
            root = Path(temporary); source = root / 'source'
            for name, raw in self.raw.items():
                path = source / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
            with (source / CONFIG['compiled_file']).open('rb') as compiled, (source / CONFIG['source_file']).open('rb') as rpy:
                imported = create_workspace({CONFIG['compiled_file']: compiled, CONFIG['source_file']: rpy},
                    profile(self.raw), root / 'workspace', assets, formats, context=CONTEXT, reserve_bytes=0)
            self.assertEqual(len(imported.manifest['assets']), 1)
            self.assertEqual({row['name'] for row in imported.manifest['sources']}, set(self.raw))
            noop = export_workspace(imported.root, root / 'noop', assets, formats, reserve_bytes=0)
            self.assertEqual({name: (noop.root / name).read_bytes() for name in self.raw}, self.raw)
            asset = imported.manifest['assets'][0]; native = (imported.root / asset['document_path']).read_bytes()
            document = formats.parse('vn_renpy_container:rpyc', native, DIALECT)
            replacement = formats.render(document, {document.units[0].key: 'Owned host Ś日本語'}, DIALECT)
            edited = export_workspace(imported.root, root / 'edited', assets, formats,
                document_replacements={asset['document_path']: replacement}, reserve_bytes=0)
            changed = {name: (edited.root / name).read_bytes() for name in self.raw}
            self.assertEqual(changed[CONFIG['compiled_file']], replacement)
            self.assertEqual(changed[CONFIG['source_file']], SOURCE)
            fresh_profile = replace(profile(self.raw), sources=(replace(profile(self.raw).sources[0],
                files=tuple(NativeFile(name, sha256(changed[name]).hexdigest()) for name in changed)),))
            with (edited.root / CONFIG['compiled_file']).open('rb') as compiled, (edited.root / CONFIG['source_file']).open('rb') as rpy:
                fresh = create_workspace({CONFIG['compiled_file']: compiled, CONFIG['source_file']: rpy}, fresh_profile,
                    root / 'fresh', assets, formats, context=CONTEXT, reserve_bytes=0)
            self.assertEqual(len(fresh.manifest['assets']), 1)
            self.assertEqual(formats.parse('vn_renpy_container:rpyc',
                (fresh.root / fresh.manifest['assets'][0]['document_path']).read_bytes(), DIALECT).units[0].source, 'Owned host Ś日本語')
            for name, original in self.raw.items():
                encoded, decoded = BytesIO(), BytesIO()
                delta.encode(BytesIO(original), BytesIO(changed[name]), encoded, original_size=len(original), output_size=len(changed[name]))
                delta.decode(BytesIO(original), BytesIO(encoded.getvalue()), decoded, original_size=len(original), output_size=len(changed[name]))
                self.assertEqual(decoded.getvalue(), changed[name])
            self.assertEqual({name: (source / name).read_bytes() for name in self.raw}, self.raw)
            self.assertIn('package', profile_to_dict(fresh_profile)['sources'][0])
