# SPDX-License-Identifier: GPL-3.0-only
"""Owned mixed literals, complete-pair host and disposable managed app import."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
import zlib

from plugins.vn_renpy_container import compiled as C, compiled_editable as E, paired_source as P
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches import delta
from scriptneko.sdk import (CodecRef, Document, FormatError, GameAssetRule, GamePackage,
    GameProfile, NativeFile, NativePackageContext, Unit)
import test_plugin_app as fixture
import test_rewrite_rpyc as F

CONFIG = {'variant': C.ASCII_INT_VARIANT}
PAIR = {'variant': P.VARIANT, 'compiled_file': 'game/owned.rpyc', 'source_file': 'game/owned.rpy'}
SOURCE = b'# Owned digest dependency; never execute.\r\n'
CONTEXT = NativePackageContext('en', 'pl')


def mixed(variant=C.ASCII_INT_VARIANT, *, only_opaque=False):
    if variant == C.FRAMED_VARIANT:
        from tests.test_renpy_framed85 import frame, say, word
        import struct
        meta = b'}(' + word('version') + b'J' + struct.pack('<i', 5003000) + word('key') + word('unlocked') + b'u'
        literal = b'' if only_opaque else say('Owned editable')
        body = meta + b'](' + literal + say('Owned unsupported % interpolation') + b'e\x86.'
        return F.fixture([], variant=variant, inner=b'\x80\x05' + frame(body))
    rows = [] if only_opaque else [F.say(F.text('Owned editable'))]
    rows += [F.say(F.text('Owned opaque shared') + b'q\x01'),
             F.record('Python', [('code', b'h\x01')]),
             F.say(F.text('Owned unsupported % interpolation'))]
    if variant in C.LEGACY_VARIANTS:
        return zlib.compress(F.payload(rows)) + F.TRAILER
    return F.fixture(rows, variant=variant)


def physical_pair():
    raw = mixed()
    return {PAIR['compiled_file']: raw[:-16] + P.normalized_source_md5(SOURCE), PAIR['source_file']: SOURCE}


def profile(values):
    return GameProfile('owned_editable:pair', '1.0.0', 'Owned editable pair', 'Owned', 'Synthetic', (
        GamePackage(PAIR['compiled_file'], CodecRef(P.CID, '1.0.0', PAIR),
            tuple(NativeFile(name, sha256(raw).hexdigest()) for name, raw in values.items()),
            (GameAssetRule(PAIR['compiled_file'], 'dialogue', CodecRef(E.EditableCompiledRpycLiterals.format_id, '1.0.0', CONFIG)),
             GameAssetRule(PAIR['source_file'], 'passthrough'))),))


def registries():
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_package_codec(P.PairedRpycSourceCodec())
    formats.register(E.EditableCompiledRpycLiterals())
    return assets, formats


class EditableProjectionTests(unittest.TestCase):
    def test_mixed_projection_preserves_parent_keys_order_raw_and_diagnostics(self):
        raw = mixed()
        parent = C.CompiledRpycLiterals().parse(raw, CONFIG)
        document = E.EditableCompiledRpycLiterals().parse(raw, CONFIG)
        selected = tuple(unit for unit, span in zip(parent.units, parent.state.spans, strict=True) if span.editable)
        self.assertEqual(len(parent.units), 3)
        self.assertEqual(document.units, selected)
        self.assertEqual([u.source for u in document.units], ['Owned editable'])
        self.assertEqual(document.raw, raw)
        self.assertEqual(document.diagnostics, parent.diagnostics)
        self.assertEqual((document.state.parent_units, document.state.opaque_units), (3, 2))

    def test_all_existing_explicit_parent_dialects_use_identical_filtered_units(self):
        for variant in {C.LEGACY_VARIANT, C.RPC2_VARIANT} | C.ADDED_VARIANTS:
            config = {'variant': variant}
            raw = mixed(variant)
            with self.subTest(variant=variant):
                parent = C.CompiledRpycLiterals().parse(raw, config)
                codec = E.EditableCompiledRpycLiterals()
                document = codec.parse(raw, config)
                self.assertEqual(document.units, tuple(u for u, span in zip(parent.units, parent.state.spans, strict=True) if span.editable))
                self.assertEqual(codec.render(document, {}, config), raw)
                changed = codec.render(document, {document.units[0].key: 'Owned translation'}, config)
                self.assertEqual(codec.parse(changed, config).units[0].source, 'Owned translation')

    def test_opaque_only_document_exposes_no_importable_units(self):
        raw = mixed(only_opaque=True)
        codec = E.EditableCompiledRpycLiterals()
        document = codec.parse(raw, CONFIG)
        self.assertEqual(document.units, ())
        self.assertEqual(document.state.opaque_units, 2)
        self.assertEqual(codec.render(document, {}, CONFIG), raw)
        parent = C.CompiledRpycLiterals().parse(raw, CONFIG)
        with self.assertRaises(FormatError) as caught:
            C.CompiledRpycLiterals().render(parent, {parent.units[0].key: 'Forbidden'}, CONFIG)
        self.assertEqual(caught.exception.diagnostic.code, 'read_only')

    def test_empty_equal_and_changed_render_preserve_every_opaque_instruction(self):
        raw = mixed()
        codec = E.EditableCompiledRpycLiterals()
        document = codec.parse(raw, CONFIG)
        parent = C.CompiledRpycLiterals().parse(raw, CONFIG)
        self.assertEqual(codec.render(document, {}, CONFIG), raw)
        self.assertEqual(codec.render(document, {document.units[0].key: document.units[0].source}, CONFIG), raw)
        for value in ('Owned substantially longer Ś日本語', '', '   '):
            targets = {document.units[0].key: value}
            changed = codec.render(document, targets, CONFIG)
            self.assertEqual(changed, C.CompiledRpycLiterals().render(parent, targets, CONFIG))
            before, after = C._frame(raw, CONFIG['variant']), C._frame(changed, CONFIG['variant'])
            self.assertEqual(after.payload, before.payload.replace(F.text('Owned editable'), F.text(value), 1))
            self.assertEqual((after.inactive, after.trailer), (before.inactive, before.trailer))
            full = C.CompiledRpycLiterals().parse(changed, CONFIG)
            self.assertEqual(tuple(u for u, span in zip(full.units, full.state.spans, strict=True) if not span.editable), parent.units[1:])

    def test_hidden_keys_and_forged_projection_are_refused(self):
        raw = mixed()
        codec = E.EditableCompiledRpycLiterals()
        document = codec.parse(raw, CONFIG)
        hidden = C.CompiledRpycLiterals().parse(raw, CONFIG).units[1]
        with self.assertRaises(FormatError) as caught:
            codec.render(document, {hidden.key: 'Forbidden'}, CONFIG)
        self.assertEqual(caught.exception.diagnostic.code, 'unknown_key')
        for forged in (replace(document, units=document.units + (hidden,)),
                       replace(document, format_id='vn_renpy_container:rpyc'),
                       replace(document, state=replace(document.state, opaque_units=0)),
                       replace(document, units=(replace(document.units[0], order=0),))):
            with self.subTest(forged=forged.format_id), self.assertRaises(FormatError) as caught:
                codec.render(forged, {}, CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'snapshot')

    def test_missing_state_document_unit_and_diagnostic_fields_are_typed(self):
        codec = E.EditableCompiledRpycLiterals()
        for role in ('state', 'raw', 'unit', 'diagnostic'):
            document = codec.parse(mixed(), CONFIG)
            target, field = {'state': (document.state, 'variant'), 'raw': (document, 'raw'),
                'unit': (document.units[0], 'key'), 'diagnostic': (document.diagnostics[0], 'code')}[role]
            object.__delattr__(target, field)
            with self.subTest(role=role), self.assertRaises(FormatError) as caught:
                codec.render(document, {}, CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'snapshot')

    def test_missing_default_or_extra_instance_fields_cannot_use_class_fallback(self):
        codec = E.EditableCompiledRpycLiterals()
        for role, field in (('document', 'api_version'), ('unit', 'target'),
                            ('unit', 'speaker'), ('unit', 'gender'), ('unit', 'order'),
                            ('diagnostic', 'location'), ('diagnostic', 'severity')):
            document = codec.parse(mixed(), CONFIG)
            target = {'document': document, 'unit': document.units[0], 'diagnostic': document.diagnostics[0]}[role]
            object.__delattr__(target, field)
            with self.subTest(role=role, field=field), self.assertRaises(FormatError) as caught:
                codec.render(document, {}, CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'snapshot')
        for role in ('document', 'unit', 'diagnostic'):
            document = codec.parse(mixed(), CONFIG)
            target = {'document': document, 'unit': document.units[0], 'diagnostic': document.diagnostics[0]}[role]
            object.__setattr__(target, 'unknown_field', True)
            with self.subTest(role=role), self.assertRaises(FormatError) as caught:
                codec.render(document, {}, CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'snapshot')

    def test_config_and_target_callbacks_cannot_mutate_the_original_snapshot(self):
        codec = E.EditableCompiledRpycLiterals()
        for role in ('config', 'targets'):
            document = codec.parse(mixed(), CONFIG)
            payload = CONFIG if role == 'config' else {document.units[0].key: 'Owned target'}
            class Hostile(Mapping):
                def __len__(self): return len(payload)
                def __iter__(self): return iter(payload)
                def __getitem__(self, key): return payload[key]
                def items(self):
                    object.__setattr__(document, 'units', ())
                    return payload.items()
            with self.subTest(role=role), self.assertRaises(FormatError) as caught:
                codec.render(document, {} if role == 'config' else Hostile(), Hostile() if role == 'config' else CONFIG)
            self.assertEqual(caught.exception.diagnostic.code, 'snapshot')

    def test_late_parent_return_and_final_cancellation_mutations_cannot_succeed(self):
        document = E.EditableCompiledRpycLiterals().parse(mixed(), CONFIG)
        codec = E.EditableCompiledRpycLiterals()
        original = codec._parent.render
        def mutated(*args):
            result = original(*args)
            object.__setattr__(document.state, 'opaque_units', 0)
            return result
        with patch.object(codec._parent, 'render', side_effect=mutated), self.assertRaises(FormatError):
            codec.render(document, {}, CONFIG)
        class Counter:
            calls = 0
            threshold = None
            def check(self):
                self.calls += 1
                if self.calls == self.threshold:
                    object.__setattr__(document, 'raw', b'changed')
        counter = Counter()
        codec = E.EditableCompiledRpycLiterals(counter)
        document = codec.parse(mixed(), CONFIG)
        counter.calls = 0
        codec.render(document, {}, CONFIG)
        count = counter.calls
        counter.calls, counter.threshold = 0, count
        with self.assertRaises(FormatError) as caught:
            codec.render(document, {}, CONFIG)
        self.assertEqual(caught.exception.diagnostic.code, 'snapshot')

    def test_mapping_overflow_foreign_values_and_aggregate_work_are_bounded(self):
        class Overflow(Mapping):
            def __len__(self): raise OverflowError('Owned oversized declaration')
            def __iter__(self): return iter(())
            def __getitem__(self, key): raise KeyError(key)
        with self.assertRaises(FormatError):
            E.configuration(Overflow())
        with self.assertRaises(FormatError):
            E.targets(Overflow(), {'a'})
        class Equal:
            def __eq__(self, other): raise AssertionError('Foreign equality is not authorization')
        with self.assertRaises(FormatError):
            E.targets({'a': Equal()}, {'a'})
        with patch.object(E, 'MAX_BYTES', 3), self.assertRaises(FormatError) as caught:
            E.targets({'a': 'xx', 'b': 'yy'}, {'a', 'b'})
        self.assertEqual(caught.exception.diagnostic.code, 'limit')

    def test_unknown_config_and_control_changes_still_refuse(self):
        codec = E.EditableCompiledRpycLiterals()
        for config in ({}, {'variant': 'unknown'}, CONFIG | {'extra': True}):
            with self.assertRaises(FormatError):
                codec.parse(mixed(), config)
        document = codec.parse(mixed(), CONFIG)
        with self.assertRaises(FormatError):
            codec.render(document, {document.units[0].key: 'Owned introduced % formatting'}, CONFIG)

    def test_actual_complete_pair_FileIO_workspace_edit_fresh_and_shared_deltas(self):
        values = physical_pair()
        assets, formats = registries()
        with tempfile.TemporaryDirectory(prefix='owned-editable-pair-') as temporary:
            root = Path(temporary)
            sources = root / 'sources'
            for name, raw in values.items():
                path = sources / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(raw)
            def imported(paths, selected, destination):
                with (paths / PAIR['compiled_file']).open('rb', buffering=0) as compiled, (paths / PAIR['source_file']).open('rb', buffering=0) as source:
                    return create_workspace({PAIR['compiled_file']: compiled, PAIR['source_file']: source}, selected,
                        destination, assets, formats, context=CONTEXT, import_kinds=['dialogue'], reserve_bytes=0)
            workspace = imported(sources, profile(values), root / 'workspace')
            self.assertEqual(len(workspace.manifest['assets']), 1)
            asset = workspace.manifest['assets'][0]
            self.assertEqual(asset['units'], 1)
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            self.assertEqual({name: (noop.root / name).read_bytes() for name in values}, values)
            doc = formats.parse(E.EditableCompiledRpycLiterals.format_id, values[PAIR['compiled_file']], CONFIG)
            wanted = formats.render(doc, {doc.units[0].key: 'Owned facade host translation Ś日本語'}, CONFIG)
            edited = export_workspace(workspace.root, root / 'edited', assets, formats,
                document_replacements={asset['document_path']: wanted}, reserve_bytes=0)
            actual = {name: (edited.root / name).read_bytes() for name in values}
            self.assertEqual(actual, values | {PAIR['compiled_file']: wanted})
            fresh = imported(edited.root, profile(actual), root / 'fresh')
            native = (fresh.root / fresh.manifest['assets'][0]['document_path']).read_bytes()
            self.assertEqual(formats.parse(E.EditableCompiledRpycLiterals.format_id, native, CONFIG).units[0].source,
                'Owned facade host translation Ś日本語')
            full = C.CompiledRpycLiterals().parse(native, CONFIG)
            self.assertEqual([u.source for u, span in zip(full.units, full.state.spans, strict=True) if not span.editable],
                ['Owned opaque shared', 'Owned unsupported % interpolation'])
            for name, raw in values.items():
                encoded, decoded = BytesIO(), BytesIO()
                delta.encode(BytesIO(raw), BytesIO(actual[name]), encoded, original_size=len(raw), output_size=len(actual[name]))
                delta.decode(BytesIO(raw), BytesIO(encoded.getvalue()), decoded, original_size=len(raw), output_size=len(actual[name]))
                self.assertEqual(decoded.getvalue(), actual[name])
            self.assertEqual({name: (sources / name).read_bytes() for name in values}, values)


class ManagedEditableImportTests(fixture.AppTestCase):
    def test_managed_import_baseline_and_AI_preparation_exclude_opaque_literals(self):
        runtime = fixture.application._get_current_object()
        client = runtime.app.test_client()
        fixture.authenticate(client)
        runtime.config.update({'PLUGINS': {'vn_renpy_container': {'enabled': True}}})
        runtime.plugins.load('vn_renpy_container')
        values = physical_pair()
        selected = profile(values)
        runtime.game_assets.register_game_profile(selected)
        operation = uuid4().hex
        body = {'name': 'Owned editable import', 'folder': 'Owned-' + operation[:12],
            'profile_id': selected.profile_id, 'profile_version': selected.version, 'operation_id': operation,
            'source_locale': 'en', 'target_locale': 'pl', 'import_kinds': ['dialogue'],
            'files': [{'name': name, 'size': len(raw)} for name, raw in values.items()]}
        with patch.object(runtime.plugins, 'generate', side_effect=AssertionError('No AI provider call')) as generate:
            response = client.post('/api/v1/game-assets/imports', json=body)
            self.assertEqual(response.status_code, 202, response.json)
            for name, raw in values.items():
                response = client.put('/api/v1/game-assets/imports/' + operation + '/sources/' + name + '/parts/0',
                    data=raw, content_type='application/octet-stream', headers={'X-Part-SHA256': sha256(raw).hexdigest()})
                self.assertEqual(response.status_code, 200, response.json)
            response = client.post('/api/v1/game-assets/imports/' + operation + '/seal', json={})
            self.assertEqual(response.status_code, 202, response.json)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                result = runtime.game_asset_projects.status(1, operation)
                if result['state'] in ('ready', 'failed'):
                    break
                time.sleep(.02)
            self.assertEqual(result['state'], 'ready', result)
            project_id, = [result['project']['id']]
            self.assertEqual(len(result['files']), 1)
            file_key, = result['files']
            recipe = runtime.transfers.selected_recipe(project_id, file_key)
            with runtime.project_work() as work:
                row = work.connection.execute('SELECT b.snapshot FROM document_baselines b JOIN documents d ON d.id=b.document_id WHERE d.project_id=?',
                    (project_id,)).fetchone()
            units = json.loads(row['snapshot'])['units']
            self.assertEqual([unit['source'] for unit in units], ['Owned editable'])
            prepared = runtime.jobs.prepare_file(project_id, file_key, {'BATCH_SIZE': 10}, recipe)
            self.assertEqual([unit[2] for unit in prepared['units']], ['Owned editable'])
            self.assertEqual(sum(len(batch['snapshot']['units']) for batch in prepared['batches']), 1)
            self.assertNotIn('Owned opaque shared', json.dumps(prepared['batches'], ensure_ascii=False))
            self.assertNotIn('Owned unsupported % interpolation', json.dumps(prepared['batches'], ensure_ascii=False))
            generate.assert_not_called()
