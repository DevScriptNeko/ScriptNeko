# SPDX-License-Identifier: GPL-3.0-only
"""Independent synthetic v15 archives and aligned marked TextAssets only."""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
from types import MappingProxyType
import unittest
from unittest.mock import patch

from plugins.vn_unity_container import v15_batch as batch
from scriptneko.sdk import FormatError, GameAssetError
from plugins.vn_unity_container.serialized_v15 import V15SerializedArchiveCodec, VARIANT as ARCHIVE, private_index
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as LEGACY
from plugins.vn_unity_container.marked_textasset import MarkedTextAsset, VARIANT as FORMAT, controls
from plugins.vn_unity_container.textasset_v15 import decode, encode
from plugins.vn_unity_container.v15_batch import V15BatchArchiveCodec
import plugins.vn_unity_container.serialized_v15 as V15

AC = {'variant': ARCHIVE, 'unity_version': '5.3.4f1'}
FC = {'variant': FORMAT, 'unity_version': '5.3.4f1', 'marker_prefixes': ['otome', 'bbl']}
SCRIPT = ('[settext text=opaque]\r\n{otome:1:opaque:speaker:0};Hello[r] world[p]\r\n'
    ';owned comment\n{bbl:2:opaque:0};Goodbye[l]\n{other:3};Opaque\n{otome:4} opaque\n')


def aligned(raw): return struct.pack('<i', len(raw)) + raw + bytes(-len(raw) % 4)


def asset(text=SCRIPT, *, pathname=b'', bom=b'', tail=b''):
    return aligned(b'Owned original name') + aligned(bom + text.encode('utf-8')) + aligned(pathname) + tail


def fixture(*, unity='5.3.4f1', target=5, opaque=32, overlap=False, type_id=49, stripped=1):
    payloads = [asset(), bytes((n * 17) % 256 for n in range(opaque)), asset('{otome:other};Keep me[r]\n')]
    body, records = bytearray(b'GAP!!!!!'), []
    for number, (class_id, key, payload) in enumerate(zip((49, 114, 49), (type_id, -7, 49), payloads, strict=True)):
        body += bytes(-len(body) % 8)
        records.append((number + 1, class_id, key, len(body), len(payload), -1 if key >= 0 else 0, stripped if key < 0 else 0))
        body += payload
    body += b'OWNED-UNREFERENCED-TAIL'
    metadata = bytearray(unity.encode() + b'\0' + struct.pack('<iBi', target, 0, 2))
    metadata += struct.pack('<i', 49) + b'H' * 16 + struct.pack('<i', -7) + b'S' * 16 + b'T' * 16
    metadata += struct.pack('<i', len(records))
    for path_id, class_id, key, offset, size, script_index, flag in records:
        metadata += bytes(-(20 + len(metadata)) % 4)
        if overlap and path_id == 3: offset = records[0][3]
        metadata += struct.pack('<qIIiHhB', path_id, offset, size, key, class_id, script_index, flag)
    metadata += struct.pack('<ii', 0, 0) + b'\0'
    data_offset = 4096
    raw = (struct.pack('>4I', len(metadata), data_offset + len(body), 15, data_offset) + bytes(4)
        + metadata + bytes(data_offset - 20 - len(metadata)) + body)
    return raw


class Owned(unittest.TestCase):
    def setUp(self): self.archive, self.format = V15SerializedArchiveCodec(), MarkedTextAsset()
    def doc(self): return self.format.parse(asset(), FC)
    def test_exact_aligned_three_fields_and_unknown_tails_refuse(self):
        raw = asset(); state = decode(raw)
        self.assertEqual(state.text, SCRIPT); self.assertEqual(state.suffix, bytes(4))
        self.assertEqual(encode(state, SCRIPT), raw)
        for bad in (asset(pathname=b'not-empty'), asset(tail=b'unknown'), raw[:-1]):
            with self.assertRaises(FormatError): decode(bad)
        bad = bytearray(raw); bad[4 + len(b'Owned original name')] = 1
        with self.assertRaises(FormatError): decode(bytes(bad))

    def test_marker_suffixes_only_and_all_other_lines_opaque(self):
        doc = self.doc(); self.assertEqual([unit.source for unit in doc.units], ['Hello[r] world[p]', 'Goodbye[l]'])
        self.assertEqual([unit.key for unit in doc.units], ['marker-line-000002', 'marker-line-000004'])
        self.assertTrue(all(unit.speaker is None and unit.gender == 'unknown' for unit in doc.units))
        self.assertEqual(self.format.render(doc, {}, FC), doc.raw)
        self.assertEqual(self.format.render(doc, {unit.key: unit.source for unit in doc.units}, FC), doc.raw)

    def test_long_short_unicode_changes_and_byte_lengths_reparse(self):
        doc = self.doc(); key = doc.units[0].key
        for target in ('Żółw[r]猫[p]', 'Translation ' * 1000 + '[r]done[p]', 'X[r]Y[p]'):
            edited = self.format.render(doc, {key: target}, FC); fresh = self.format.parse(edited, FC)
            self.assertEqual(fresh.units[0].source, target); self.assertEqual(fresh.units[1], doc.units[1])
            self.assertEqual(fresh.state.native.prefix, doc.state.native.prefix)
            self.assertEqual(fresh.state.native.suffix, doc.state.native.suffix)
            self.assertTrue(fresh.state.native.text.startswith('[settext text=opaque]\r\n'))
            self.assertIn(';owned comment\n', fresh.state.native.text)
            self.assertIn('{other:3};Opaque\n{otome:4} opaque\n', fresh.state.native.text)
            self.assertEqual([span.marker for span in fresh.state.spans], [span.marker for span in doc.state.spans])
        self.assertEqual(doc.raw, asset())

    def test_newline_control_injection_and_reordered_or_unknown_tokens_refuse(self):
        doc = self.doc(); key = doc.units[0].key
        for target in ('bad\n[r]world[p]', 'bad[p]world[r]', 'bad[r]world[p][evil]',
            'bad[r]world[p]{injected}', 'bad[r]world[p]%', 'bad[r]world[p];', 'bad[r]world[p]\x00',
            'bad[r]world[p]\ud800'):
            with self.subTest(target=repr(target)), self.assertRaises(FormatError): self.format.render(doc, {key: target}, FC)

    def test_empty_whitespace_unknown_keys_and_bounds_are_explicit_refusals(self):
        doc = self.doc(); key = doc.units[0].key
        for targets in ({key: ''}, {key: '   '}, {'unknown': 'text'}, {key: 'x' * 65537 + '[r][p]'}, {key: False}):
            with self.assertRaises(FormatError): self.format.render(doc, targets, FC)
        with self.assertRaises(FormatError): self.format.parse(asset('\n' * 100001), FC)

    def test_unknown_unbalanced_controls_stay_opaque_and_percent_scan_is_bounded(self):
        doc = self.format.parse(asset('{otome:x};Unknown[\n{otome:y};Known[r]\n'), FC)
        self.assertEqual([u.source for u in doc.units], ['Known[r]']); self.assertEqual(doc.state.excluded_marker_lines, 1)
        with self.assertRaises(FormatError): controls('%' + '0' * 65500 + 'Z')
        with self.assertRaises(FormatError): controls('$' + 'a' * 5000)

    def test_bom_native_name_path_and_line_endings_are_retained(self):
        raw = asset(bom=b'\xef\xbb\xbf'); doc = self.format.parse(raw, FC)
        changed = self.format.render(doc, {doc.units[1].key: 'Żegnaj[l]'}, FC)
        state = decode(changed)
        self.assertEqual(state.bom, b'\xef\xbb\xbf'); self.assertEqual(state.prefix, doc.state.native.prefix)
        self.assertEqual(state.suffix, bytes(4)); self.assertEqual(state.text.count('\r\n'), SCRIPT.count('\r\n'))

    def test_format_default_fields_extra_fields_and_foreign_typed_graph_refuse(self):
        for owner, field in (('doc', 'api_version'), ('unit', 'target'), ('unit', 'gender')):
            doc = self.doc(); obj = doc if owner == 'doc' else doc.units[0]
            object.__delattr__(obj, field)
            with self.assertRaises(FormatError): self.format.render(doc, {}, FC)
        doc = self.doc(); object.__setattr__(doc.state, 'unexpected', None)
        with self.assertRaises(FormatError): self.format.render(doc, {}, FC)
        doc = self.doc(); object.__setattr__(doc.units[0], 'order', False)
        with self.assertRaises(FormatError): self.format.render(doc, {}, FC)

    def test_marker_selector_recipe_data_is_exact_and_configuration_isolated(self):
        config = {'variant': FORMAT, 'unity_version': '5.3.4f1', 'marker_prefixes': ['otome']}
        doc = self.format.parse(asset(), config); self.assertEqual(len(doc.units), 1)
        config['marker_prefixes'].append('bbl')
        with self.assertRaises(FormatError): self.format.render(doc, {}, config)
        for bad in ({**FC, 'unity_version': '5.3.6p1'}, {**FC, 'extra': 1}, {**FC, 'marker_prefixes': ['otome', 'otome']}):
            with self.assertRaises(FormatError): self.format.parse(asset(), bad)

    def test_independent_v15_class_keys_negative_binding_and_old_provider_unchanged(self):
        raw = fixture(); index = self.archive.inspect(BytesIO(raw), AC)
        self.assertEqual((index.state.format, index.state.unity_version, index.state.target), (15, '5.3.4f1', 5))
        self.assertEqual([m.state.type_id for m in index.members], [49, -7, 49])
        self.assertTrue(index.members[1].name.endswith('.object'))
        self.assertEqual(index.state.source_sha256, sha256(raw).hexdigest())
        for wrong in (fixture(unity='5.3.6p1'), fixture(target=19), fixture(type_id=0), fixture(overlap=True), fixture(stripped=2)):
            with self.assertRaises(GameAssetError): self.archive.inspect(BytesIO(wrong), AC)
        with self.assertRaises(GameAssetError): SerializedArchiveCodec().inspect(BytesIO(raw), {'variant': LEGACY, 'unity_version': '5.3.4f1'})

    def test_archive_empty_equal_noop_and_exact_member_read(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        member = index.members[0]; read = BytesIO(); self.archive.read_member(source, index, member.key, read, AC)
        self.assertEqual(read.getvalue(), asset())
        for replacements in ({}, {member.key: BytesIO(asset())}):
            output = BytesIO(); self.archive.rebuild(source, index, replacements, output, AC)
            self.assertEqual(output.getvalue(), raw)

    def test_native_text_edit_append_preserves_every_old_body_and_unselected_record(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC); member = index.members[0]
        doc = self.doc(); edited = self.format.render(doc, {doc.units[0].key: 'Żółw[r]猫[p]'}, FC)
        output = BytesIO(); self.archive.rebuild(source, index, {member.key: BytesIO(edited)}, output, AC)
        built = output.getvalue(); fresh = self.archive.inspect(BytesIO(built), AC)
        self.assertGreater(len(built), len(raw)); self.assertEqual(built[index.state.data_offset:len(raw)], raw[index.state.data_offset:])
        self.assertEqual(fresh.members[1:], index.members[1:])
        read = BytesIO(); self.archive.read_member(BytesIO(built), fresh, fresh.members[0].key, read, AC)
        self.assertEqual(read.getvalue(), edited); self.assertEqual(self.format.parse(read.getvalue(), FC).units[0].source, 'Żółw[r]猫[p]')
        allowed = {4, 5, 6, 7, *range(member.state.offset_field, member.state.offset_field + 4),
            *range(member.state.size_field, member.state.size_field + 4)}
        self.assertTrue(all(a == b or number in allowed for number, (a, b) in enumerate(zip(raw[:4096], built[:4096], strict=True))))
        self.assertEqual(source.getvalue(), raw)

    def test_archive_missing_default_lookup_alias_and_extra_fields_refuse_before_output(self):
        raw = fixture()
        for kind in ('default', 'lookup', 'alias', 'extra', 'bool'):
            index = self.archive.inspect(BytesIO(raw), AC); output = BytesIO()
            if kind == 'default': object.__delattr__(index, 'api_version')
            elif kind == 'lookup': object.__setattr__(index, '_members_by_key', {})
            elif kind == 'alias': object.__setattr__(index.members[0], 'state', replace(index.members[0].state))
            elif kind == 'extra': object.__setattr__(index.state, 'extra', None)
            else: object.__setattr__(index.members[0], 'size', True)
            with self.assertRaises(GameAssetError): self.archive.rebuild(BytesIO(raw), index, {}, output, AC)
            self.assertEqual(output.getvalue(), b'')

    def test_output_callback_snapshot_and_mapping_changes_cannot_redirect_captured_inputs(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        replacements = {index.members[0].key: BytesIO(asset('{otome:x};Edited[r]\n'))}; config = dict(AC)
        class Output(BytesIO):
            def write(self, value):
                replacements.clear(); config['variant'] = 'changed'
                return super().write(value)
        output = Output(); self.archive.rebuild(source, index, replacements, output, config)
        fresh = self.archive.inspect(BytesIO(output.getvalue()), AC); read = BytesIO()
        self.archive.read_member(BytesIO(output.getvalue()), fresh, fresh.members[0].key, read, AC)
        self.assertEqual(decode(read.getvalue()).text, '{otome:x};Edited[r]\n')

    def test_original_source_ABA_output_callback_cannot_change_private_copy(self):
        raw = fixture(opaque=100000); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        class Output(BytesIO):
            calls = 0
            def write(self, value):
                self.calls += 1
                if self.calls == 1: source.seek(70000); source.write(b'WRONG!')
                else: source.seek(70000); source.write(raw[70000:70006])
                return super().write(value)
        output = Output(); self.archive.rebuild(source, index, {}, output, AC)
        self.assertEqual(output.getvalue(), raw); self.assertEqual(source.getvalue(), raw)

    def test_replacement_changes_between_freeze_passes_refuse_before_output(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        class Changing(BytesIO):
            calls = 0
            def read(self, count):
                self.calls += 1; value = super().read(count)
                if self.calls == 1: self.seek(0); self.write(b'B' * len(value))
                return value
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            self.archive.rebuild(source, index, {index.members[0].key: Changing(asset())}, output, AC)
        self.assertEqual(output.getvalue(), b'')

    def test_alias_inputs_and_unknown_member_are_refused(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        with self.assertRaises(GameAssetError): self.archive.rebuild(source, index, {}, source, AC)
        with self.assertRaises(GameAssetError): self.archive.rebuild(source, index, {index.members[0].key: source}, BytesIO(), AC)
        with self.assertRaises(GameAssetError): self.archive.rebuild(source, index, {'unknown': BytesIO(b'x')}, BytesIO(), AC)

    def test_callback_cursor_movements_cannot_redirect_native_reads(self):
        raw = fixture(opaque=100000); source = BytesIO(raw)
        class Cancellation:
            def check(self): source.seek(0)
        codec = V15SerializedArchiveCodec(Cancellation()); index = codec.inspect(source, AC)
        class Output(BytesIO):
            def write(self, value): source.seek(0); return super().write(value)
        output = Output(); codec.rebuild(source, index, {}, output, AC)
        self.assertEqual(output.getvalue(), raw)

    def test_foreign_unit_span_and_archive_member_properties_are_not_called(self):
        calls = []
        class Foreign:
            @property
            def key(self): calls.append('key'); return 'bad'
            def __eq__(self, _other): calls.append('equals'); return True
        doc = self.doc(); object.__setattr__(doc.state.spans[0], 'key', Foreign())
        with self.assertRaises(FormatError): self.format.render(doc, {}, FC)
        raw = fixture(); index = self.archive.inspect(BytesIO(raw), AC)
        object.__setattr__(index, 'members', (Foreign(), *index.members[1:]))
        with self.assertRaises(GameAssetError): self.archive.read_member(BytesIO(raw), index, 'object-000000', BytesIO(), AC)
        self.assertEqual(calls, [])

    def test_archive_source_and_replacement_size_cap_precede_payload_reads(self):
        class TooLarge(BytesIO):
            fake = False
            reads = 0
            def seek(self, position, whence=0):
                self.fake = whence == 2
                return super().seek(position, whence)
            def tell(self): return 64 * 1024**2 + 1 if self.fake else super().tell()
            def read(self, count): self.reads += 1; raise AssertionError('Oversize payload must not be read')
        source = TooLarge()
        with self.assertRaises(GameAssetError): self.archive.inspect(source, AC)
        self.assertEqual(source.reads, 0)
        raw = fixture(); index = self.archive.inspect(BytesIO(raw), AC); incoming = TooLarge()
        with self.assertRaises(GameAssetError): self.archive.rebuild(BytesIO(raw), index,
            {index.members[0].key: incoming}, BytesIO(), AC)
        self.assertEqual(incoming.reads, 0)

    def test_cancellation_does_not_publish_partial_native_output(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        class Cancelled:
            def check(self): raise GameAssetError('cancelled', 'Owned cancellation')
        codec = V15SerializedArchiveCodec(Cancelled()); output = BytesIO()
        with self.assertRaises(GameAssetError): codec.rebuild(source, index, {}, output, AC)
        self.assertEqual(output.getvalue(), b''); self.assertEqual(source.getvalue(), raw)

    def test_source_callback_mutation_of_public_snapshot_refuses_before_output(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        class Callback:
            def check(self): object.__setattr__(index.state, 'source_sha256', '0' * 64)
        codec = V15SerializedArchiveCodec(Callback()); output = BytesIO()
        with self.assertRaises(GameAssetError): codec.rebuild(source, index, {}, output, AC)
        self.assertEqual(output.getvalue(), b'')

    def test_hostile_instance_dictionary_keys_are_rejected_without_hash_or_equals_callbacks(self):
        calls = []
        class Key:
            def __hash__(self): calls.append('hash'); return hash('api_version')
            def __eq__(self, _other): calls.append('equals'); return True
        doc = self.doc(); values = object.__getattribute__(doc, '__dict__')
        del values['api_version']; values[Key()] = 1; calls.clear()
        with self.assertRaises(FormatError): self.format.render(doc, {}, FC)
        self.assertEqual(calls, [])
        raw = fixture(); index = self.archive.inspect(BytesIO(raw), AC)
        values = object.__getattribute__(index, '__dict__'); del values['api_version']; values[Key()] = 1; calls.clear()
        with self.assertRaises(GameAssetError): self.archive.rebuild(BytesIO(raw), index, {}, BytesIO(), AC)
        self.assertEqual(calls, [])

    def test_foreign_mapping_proxy_backing_is_rejected_before_all_mapping_callbacks(self):
        raw = fixture(); index = self.archive.inspect(BytesIO(raw), AC); calls = []
        real = index._members_by_key
        class Foreign(Mapping):
            def __iter__(self): calls.append('iter'); return iter(real)
            def __len__(self): calls.append('len'); return len(real)
            def __getitem__(self, key): calls.append('get'); return real[key]
        object.__setattr__(index, '_members_by_key', MappingProxyType(Foreign())); calls.clear()
        output = BytesIO()
        with self.assertRaises(GameAssetError): self.archive.rebuild(BytesIO(raw), index, {}, output, AC)
        self.assertEqual(calls, []); self.assertEqual(output.getvalue(), b'')

    def test_config_and_target_callbacks_cannot_coherently_redirect_original_document(self):
        for callback in ('config', 'targets'):
            doc = self.doc(); alternate = self.format.parse(asset('{otome:other};Different[r]\n'), FC)
            class Redirect(Mapping):
                def __iter__(self): return iter(FC if callback == 'config' else {})
                def __len__(self): return len(FC) if callback == 'config' else 0
                def __getitem__(self, key): return FC[key]
                def items(self):
                    values = object.__getattribute__(doc, '__dict__')
                    values.clear(); values.update(object.__getattribute__(alternate, '__dict__'))
                    return (FC if callback == 'config' else {}).items()
            with self.assertRaises(FormatError):
                self.format.render(doc, Redirect() if callback == 'targets' else {}, Redirect() if callback == 'config' else FC)

    def test_archive_mapping_callbacks_cannot_redirect_coherent_source_and_index(self):
        for operation in ('read', 'rebuild'):
            raw = fixture(); changed = raw.replace(b'Hello', b'Other', 1)
            source = BytesIO(raw); index = self.archive.inspect(source, AC)
            alternate = self.archive.inspect(BytesIO(changed), AC); output = BytesIO()
            class Redirect(Mapping):
                def __iter__(self): return iter(AC if operation == 'read' else {})
                def __len__(self): return len(AC) if operation == 'read' else 0
                def __getitem__(self, key): return AC[key]
                def items(self):
                    source.seek(0); source.write(changed)
                    values = object.__getattribute__(index, '__dict__')
                    values.clear(); values.update(object.__getattribute__(alternate, '__dict__'))
                    return (AC if operation == 'read' else {}).items()
            with self.assertRaises(GameAssetError):
                if operation == 'read': self.archive.read_member(source, index, 'object-000000', output, Redirect())
                else: self.archive.rebuild(source, index, Redirect(), output, AC)
            self.assertEqual(output.getvalue(), b'')

    def test_late_document_mutation_is_detected_on_empty_and_changed_render(self):
        for edited in (False, True):
            original = self.doc(); alternate = self.format.parse(asset('{otome:x};Other[r]\n'), FC)
            class Late(MarkedTextAsset):
                def parse(self, raw, config):
                    value = super().parse(raw, config)
                    fields = object.__getattribute__(original, '__dict__')
                    fields.clear(); fields.update(object.__getattribute__(alternate, '__dict__'))
                    return value
            targets = {original.units[0].key: 'Edited[r]again[p]'} if edited else {}
            with self.assertRaises(FormatError): Late().render(original, targets, FC)

    def test_late_index_mutation_refuses_operation_after_private_safe_output(self):
        raw = fixture(); source = BytesIO(raw); index = self.archive.inspect(source, AC)
        class Late(BytesIO):
            def write(self, value):
                if 'api_version' in vars(index): object.__delattr__(index, 'api_version')
                return super().write(value)
        output = Late()
        with self.assertRaises(GameAssetError): self.archive.rebuild(source, index, {}, output, AC)
        self.assertEqual(source.getvalue(), raw)

    def test_child_output_size_limit_is_checked_by_parent_projection_before_publication(self):
        raw = fixture(); source = BytesIO(raw)
        with patch.object(V15, 'MAX_FILE', len(raw) + 16):
            index = self.archive.inspect(source, AC); output = BytesIO()
            incoming = BytesIO(asset('{otome:x};A longer replacement[r]\n'))
            with self.assertRaises(GameAssetError): self.archive.rebuild(source, index,
                {index.members[0].key: incoming}, output, AC)
            self.assertEqual(output.getvalue(), b''); self.assertEqual(source.getvalue(), raw)

    def test_unsupported_percent_identifiers_are_opaque_and_cannot_be_truncated(self):
        for token in ('%lld', '%hhd', '%zd', '%p', '%n', '%I64d', '% q', '%_s', "%'lld", "%1$'08d", '%$custom', '%:x', '%?'):
            with self.assertRaises(FormatError): controls(token)
            raw = asset('{otome:x};Value ' + token + '\n'); doc = self.format.parse(raw, FC)
            self.assertEqual(doc.units, ()); self.assertEqual(doc.state.excluded_marker_lines, 1)
            self.assertEqual(self.format.render(doc, {}, FC), raw)
            with self.assertRaises(FormatError): self.format.render(doc, {'marker-line-000001': 'Value %'}, FC)
        doc = self.format.parse(asset('{otome:x};Value %\n'), FC)
        with self.assertRaises(FormatError): self.format.render(doc, {doc.units[0].key: 'Value %lld'}, FC)

    def test_recognized_percent_prefix_cannot_truncate_an_ambiguous_identifier(self):
        for token in ('%something', '%sword', '%s_quest', '%d0'):
            with self.assertRaises(FormatError): controls(token)
            raw = asset('{otome:x};Value ' + token + '\n'); doc = self.format.parse(raw, FC)
            self.assertEqual(doc.units, ()); self.assertEqual(self.format.render(doc, {}, FC), raw)
        self.assertEqual(controls('%d apples, %s.'), ('%d', '%s'))

    def test_optional_batch_matches_genuine_registry_single_member_bytes_and_constant_inspection(self):
        from scriptneko.game_assets import GameAssetRegistry
        class Counted(V15BatchArchiveCodec):
            inspections = 0
            def inspect(self, source, config): self.inspections += 1; return super().inspect(source, config)
        codec, registry = Counted(), GameAssetRegistry(); registry.register_archive_codec(codec)
        raw = fixture(); source = BytesIO(raw); index = registry.inspect(codec.codec_id, source, AC, version='1.0.0')
        expected = {}
        for member in index.members:
            output = BytesIO(); registry.read_member(codec.codec_id, source, index, member.key, output, AC, version='1.0.0')
            expected[member.key] = output.getvalue()
        codec.inspections = 0; observed = {}
        registry.read_members(codec.codec_id, source, index, tuple(expected),
            lambda member, value: observed.__setitem__(member.key, value), AC, version='1.0.0')
        self.assertEqual(observed, expected); self.assertLessEqual(codec.inspections, 4)

    def test_batch_factory_and_consumer_lifetimes_use_sdk_revoked_writers(self):
        from scriptneko.game_assets import GameAssetRegistry
        held = []
        class Spy(V15BatchArchiveCodec):
            def read_members(self, source, index, keys, open_output, config):
                @contextmanager
                def tracked(key):
                    with open_output(key) as writer: held.append(writer); yield writer
                return super().read_members(source, index, keys, tracked, config)
        registry, codec = GameAssetRegistry(), Spy(); registry.register_archive_codec(codec)
        source = BytesIO(fixture()); index = registry.inspect(codec.codec_id, source, AC)
        registry.read_members(codec.codec_id, source, index, tuple(m.key for m in index.members), lambda _m, _r: None, AC)
        for writer in held:
            with self.assertRaises(GameAssetError): writer.write(b'')
        # A consumer's attempt during the transaction is sticky misuse, even
        # when that consumer catches the immediate revocation error.
        held.clear()
        def misuse(_member, _raw):
            with self.assertRaises(GameAssetError): held[-1].write(b'')
        with self.assertRaises(GameAssetError):
            registry.read_members(codec.codec_id, source, index, tuple(m.key for m in index.members), misuse, AC)
        self.assertEqual(len(held), 1)

    def test_batch_late_snapshot_or_selected_config_changes_cannot_return_success(self):
        from scriptneko.game_assets import GameAssetRegistry
        for kind in ('snapshot', 'config'):
            class Spy(V15BatchArchiveCodec):
                selected = None
                def read_members(self, source, index, keys, open_output, config):
                    self.selected = config
                    return super().read_members(source, index, keys, open_output, config)
            registry, codec = GameAssetRegistry(), Spy(); registry.register_archive_codec(codec)
            source = BytesIO(fixture()); index = registry.inspect(codec.codec_id, source, AC)
            def consumer(_member, _raw):
                if kind == 'snapshot': object.__setattr__(index.state, 'source_sha256', '0' * 64)
                else: codec.selected['unity_version'] = '5.3.6p1'
            with self.assertRaises(GameAssetError): registry.read_members(codec.codec_id, source, index,
                tuple(m.key for m in index.members), consumer, AC)

    def test_batch_consumer_failure_still_attempts_complete_source_closure(self):
        from scriptneko.game_assets import GameAssetRegistry
        class Source(BytesIO):
            read_bytes = 0
            def read(self, count): value = super().read(count); self.read_bytes += len(value); return value
        source = Source(fixture()); registry, codec = GameAssetRegistry(), V15BatchArchiveCodec()
        registry.register_archive_codec(codec); index = registry.inspect(codec.codec_id, source, AC)
        at_failure = []
        def consumer(_member, _raw): at_failure.append(source.read_bytes); raise MemoryError('Owned consumer')
        with self.assertRaises(MemoryError): registry.read_members(codec.codec_id, source, index,
            tuple(m.key for m in index.members), consumer, AC)
        self.assertGreater(source.read_bytes, at_failure[0])

    def test_batch_work_cancellation_does_not_suppress_source_closure_or_publish_outputs(self):
        from scriptneko.game_assets import GameAssetRegistry
        class Source(BytesIO):
            read_bytes = 0
            def read(self, count): value = super().read(count); self.read_bytes += len(value); return value
        source = Source(fixture()); index = self.archive.inspect(source, AC)
        class Cancel:
            def check(self): raise GameAssetError('cancelled', 'Owned cancellation')
        codec, registry = V15BatchArchiveCodec(Cancel()), GameAssetRegistry(); registry.register_archive_codec(codec)
        source.read_bytes = 0; received = []
        with self.assertRaises(GameAssetError): registry.read_members(codec.codec_id, source, index,
            tuple(m.key for m in index.members), lambda member, raw: received.append(member.key), AC)
        self.assertEqual(received, []); self.assertGreater(source.read_bytes, 0)

    def test_batch_literal_configuration_rejects_foreign_proxy_without_callbacks(self):
        calls = []
        class Foreign(Mapping):
            def __iter__(self): calls.append('iter'); return iter(AC)
            def __len__(self): calls.append('len'); return len(AC)
            def __getitem__(self, key): calls.append('get'); return AC[key]
        source = BytesIO(fixture()); index = self.archive.inspect(source, AC)
        config = MappingProxyType(Foreign()); calls.clear()
        with self.assertRaises(GameAssetError): V15BatchArchiveCodec().read_members(source, index,
            (), lambda _key: None, config)
        self.assertEqual(calls, [])

    def test_ordinary_owned_filesystem_host_noop_edit_fresh_all_members_and_delta(self):
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.game_assets.workspace import create_workspace, export_workspace, profile_capabilities
        from scriptneko.game_patches.delta import encode as make_delta, decode as apply_delta
        from scriptneko.sdk import (CodecRef, GameAssetRule, GameSource, GameProfile, NativePackageContext,
            profile_to_dict, profile_from_dict)
        codec, registry, formats = V15BatchArchiveCodec(), GameAssetRegistry(), FormatRegistry()
        registry.register_archive_codec(codec); formats.register(MarkedTextAsset())
        raw = fixture(); index = codec.inspect(BytesIO(raw), AC)
        rules = tuple(GameAssetRule(member.name, 'dialogue', CodecRef(self.format.format_id, '1.0.0', FC))
            for member in index.members if member.state.type_id == 49)
        profile = GameProfile('owned:hatoful-v15', '1.0.0', 'Owned generated game', 'Owned exact v15',
            'Synthetic bytes only', (GameSource('owned.assets', CodecRef(codec.codec_id, '1.0.0', AC), rules, sha256(raw).hexdigest()),))
        self.assertEqual(profile_capabilities(profile, registry, formats), {'read': True, 'write': True, 'reason': None})
        with tempfile.TemporaryDirectory(prefix='owned-v15-marked-host-') as temp:
            root = Path(temp)
            imported = create_workspace({'owned.assets': BytesIO(raw)}, profile, root / 'workspace', registry, formats,
                context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            self.assertEqual(sum(item['units'] for item in imported.manifest['assets']), 3)
            noop = export_workspace(imported.root, root / 'noop', registry, formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'owned.assets').read_bytes(), raw)
            item = imported.manifest['assets'][0]; original_body = (imported.root / item['document_path']).read_bytes()
            doc = self.format.parse(original_body, FC); target = 'Żółw[r]猫[p]'
            edited_body = self.format.render(doc, {doc.units[0].key: target}, FC)
            exported = export_workspace(imported.root, root / 'edited', registry, formats,
                document_replacements={item['document_path']: edited_body}, reserve_bytes=0)
            built = (exported.root / 'owned.assets').read_bytes()
            self.assertEqual(built[4096:len(raw)], raw[4096:])
            data = profile_to_dict(profile); data['sources'][0]['sha256'] = sha256(built).hexdigest()
            fresh = create_workspace({'owned.assets': BytesIO(built)}, profile_from_dict(data), root / 'fresh', registry, formats,
                context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            current = fresh.manifest['assets'][0]
            self.assertEqual(self.format.parse((fresh.root / current['document_path']).read_bytes(), FC).units[0].source, target)
            patch, applied = BytesIO(), BytesIO()
            make_delta(BytesIO(raw), BytesIO(built), patch, original_size=len(raw), output_size=len(built))
            apply_delta(BytesIO(raw), BytesIO(patch.getvalue()), applied, original_size=len(raw), output_size=len(built))
            self.assertEqual(applied.getvalue(), built)




def owned_body(raw,index,member):
    start=index.state.data_offset+member.state.relative_offset
    return raw[start:start+member.size]

class Checker:

    def check(self, phase='capture'):
        pass

class V15BatchTests(unittest.TestCase):

    def test_complete_index_closure_count_is_constant_across_the_batch(self):
        raw = fixture()
        codec = V15BatchArchiveCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, AC)

        @contextmanager
        def factory(key):
            yield BytesIO()
        with patch.object(batch, 'unchanged', wraps=batch.unchanged) as check:
            codec.read_members(source, index, tuple((m.key for m in index.members)), factory, dict(AC))
            self.assertLessEqual(check.call_count, 3)

    def test_first_middle_last_graph_and_config_mutations_never_return_success(self):
        for kind in ('graph', 'config'):
            for position in range(3):
                with self.subTest(kind=kind, position=position):
                    codec, source, config = (V15BatchArchiveCodec(), BytesIO(fixture()), dict(AC))
                    index = codec.inspect(source, config)
                    entered = []

                    @contextmanager
                    def factory(key):
                        if len(entered) == position:
                            if kind == 'graph':
                                object.__setattr__(index.state, 'source_sha256', '0' * 64)
                            else:
                                config['unity_version'] = 'changed'
                        entered.append(key)
                        yield BytesIO()
                    with self.assertRaises(GameAssetError):
                        codec.read_members(source, index, tuple((m.key for m in index.members)), factory, config)
                    self.assertGreaterEqual(len(entered), position + 1)

    def test_coherent_source_and_graph_redirect_cannot_change_private_member_bytes_or_pass(self):
        raw, other = (fixture(), fixture(opaque=33))
        codec, source, observed = (V15BatchArchiveCodec(), BytesIO(raw), [])
        index = codec.inspect(source, AC)
        redirected = codec.inspect(BytesIO(other), AC)

        @contextmanager
        def factory(key):
            output = BytesIO()
            if not observed:
                source.seek(0)
                source.write(other)
                source.truncate()
                for name, value in redirected.__dict__.items():
                    object.__setattr__(index, name, value)
            yield output
            observed.append(output.getvalue())
        with self.assertRaises(GameAssetError):
            codec.read_members(source, index, tuple((m.key for m in index.members)), factory, dict(AC))
        self.assertTrue(observed)
        self.assertEqual(observed[0], owned_body(raw, codec.inspect(BytesIO(raw), AC), codec.inspect(BytesIO(raw), AC).members[0]))

    def test_real_checker_cancellation_between_outputs_still_attempts_source_closure(self):

        class Source(BytesIO):
            reads = 0

            def read(self, count):
                self.reads += 1
                return super().read(count)
        checker, source = (Checker(), Source(fixture()))
        codec = V15BatchArchiveCodec(checker)
        index = codec.inspect(source, AC)
        received = []

        def stopped(phase='capture'):
            raise GameAssetError('cancelled', 'Owned stop')

        @contextmanager
        def factory(key):
            yield BytesIO()
            received.append(key)
            checker.check = stopped
        before = source.reads
        with self.assertRaises(GameAssetError):
            codec.read_members(source, index, tuple((m.key for m in index.members)), factory, dict(AC))
        self.assertEqual(len(received), 1)
        self.assertGreater(source.reads, before)

class V15LeanReadTests(unittest.TestCase):

    def test_initial_and_final_fresh_native_checks_only(self):
        codec, source = (V15BatchArchiveCodec(), BytesIO(fixture()))
        index = codec.inspect(source, AC)
        original = V15SerializedArchiveCodec.checked
        calls = []

        def observe(self, *args):
            calls.append(self.cancellation)
            return original(self, *args)
        out = BytesIO()
        with patch.object(V15SerializedArchiveCodec, 'checked', observe):
            codec.read_member(source, index, index.members[0].key, out, dict(AC))
        self.assertEqual(len(calls), 2)
        self.assertIsNone(calls[-1])
        start = index.state.data_offset + index.members[0].state.relative_offset
        self.assertEqual(out.getvalue(), source.getvalue()[start:start + index.members[0].size])

    def test_source_callback_original_graph_or_config_mutation_refuses_before_output(self):
        for kind in ('graph', 'config'):
            with self.subTest(kind=kind):

                class Source(BytesIO):
                    armed = False

                    def read(self, count):
                        if self.armed:
                            self.armed = False
                            if kind == 'graph':
                                object.__setattr__(index.state, 'source_sha256', '0' * 64)
                            else:
                                config['unity_version'] = 'changed'
                        return super().read(count)
                source, codec, config = (Source(fixture()), V15BatchArchiveCodec(), dict(AC))
                index = codec.inspect(source, config)
                source.armed = True
                output = BytesIO()
                with self.assertRaises(GameAssetError):
                    codec.read_member(source, index, index.members[0].key, output, config)
                self.assertEqual(output.getvalue(), b'')

    def test_output_callback_can_neither_redirect_private_bytes_nor_hide_source_change(self):
        raw, other = (fixture(), fixture(opaque=33))
        source, codec = (BytesIO(raw), V15BatchArchiveCodec())
        index = codec.inspect(source, AC)

        class Output(BytesIO):

            def write(self, value):
                source.seek(0)
                source.write(other)
                source.truncate()
                return super().write(value)
        output = Output()
        with self.assertRaises(GameAssetError):
            codec.read_member(source, index, index.members[0].key, output, dict(AC))
        begin = index.state.data_offset + index.members[0].state.relative_offset
        self.assertEqual(output.getvalue(), raw[begin:begin + index.members[0].size])

    def test_short_private_copy_refuses_before_output_and_attempts_final_source_check(self):

        class Source(BytesIO):
            shorten = False

            def read(self, count):
                if self.shorten:
                    self.shorten = False
                    return b''
                return super().read(count)
        source = Source(fixture())
        codec = V15BatchArchiveCodec()
        index = codec.inspect(source, AC)
        original, calls = (V15SerializedArchiveCodec.checked, [])

        def checked(self, *args):
            result = original(self, *args)
            calls.append(1)
            if len(calls) == 1:
                source.shorten = True
            return result
        output = BytesIO()
        with patch.object(V15SerializedArchiveCodec, 'checked', checked):
            with self.assertRaises(GameAssetError):
                codec.read_member(source, index, index.members[0].key, output, dict(AC))
        self.assertEqual(len(calls), 2)
        self.assertEqual(output.getvalue(), b'')

    def test_last_output_cancellation_still_fails_and_runs_no_cancel_source_closure(self):

        class Checker:
            stopped = False

            def check(self):
                if self.stopped:
                    raise GameAssetError('cancelled', 'Owned stop')
        checker, source = (Checker(), BytesIO(fixture()))
        codec = V15BatchArchiveCodec(checker)
        index = codec.inspect(source, AC)

        class Output(BytesIO):

            def write(self, value):
                checker.stopped = True
                return super().write(value)
        original, calls = (V15SerializedArchiveCodec.checked, [])

        def observe(self, *args):
            calls.append(self.cancellation)
            return original(self, *args)
        with patch.object(V15SerializedArchiveCodec, 'checked', observe):
            with self.assertRaises(GameAssetError):
                codec.read_member(source, index, index.members[0].key, Output(), dict(AC))
        self.assertEqual(calls, [checker, None])

    def test_direct_source_alias_and_unknown_key_are_refused(self):
        source, codec = (BytesIO(fixture()), V15BatchArchiveCodec())
        index = codec.inspect(source, AC)
        for key, output in ((index.members[0].key, source), ('missing', BytesIO())):
            with self.subTest(key=key), self.assertRaises(GameAssetError):
                codec.read_member(source, index, key, output, dict(AC))

if __name__ == '__main__': unittest.main()
