# SPDX-License-Identifier: GPL-3.0-only
"""Generated CSV only; no game resource path or native header values."""
import unittest
from scriptneko.sdk import FormatError, PluginContext
from scriptneko.game_assets.registry import validate_configuration
from plugins.vn_zachtronics_text.role_csv import ADJACENT_VARIANT, RoleColumnLiterals, VARIANT, Snapshot
from plugins.vn_zachtronics_text.plugin import setup

CONFIG = {'variant': VARIANT, 'field_count': 4, 'role_column': 0, 'text_column': 2,
          'roles': ['Actor', '', 'Choice'], 'neutral_roles': ['', 'Choice']}
RAW = (b'Command,sound,private-identifier,untouched\r\n'
       b'Actor,audio.wav,"Hello, _friend_!",other-language\r\n'
       b',,"Continuation",opaque\r\n'
       b'Choice,,"Choose me",opaque\r\n'
       b'Unknown,,unselected,opaque')


class RoleCsvOwned(unittest.TestCase):
    def setUp(self):
        self.codec = RoleColumnLiterals()

    def test_headerless_projection_has_only_explicit_roles_and_neutral_metadata(self):
        doc = self.codec.parse(RAW, CONFIG)
        self.assertEqual([u.key for u in doc.units], ['row-000002', 'row-000003', 'row-000004'])
        self.assertEqual([u.speaker for u in doc.units], ['Actor', None, None])
        self.assertEqual([u.source for u in doc.units], ['Hello, _friend_!', 'Continuation', 'Choose me'])

    def test_adjacent_continuations_preserve_only_uninterrupted_named_context(self):
        config = dict(CONFIG, variant=ADJACENT_VARIANT)
        raw = (RAW + b'\r\n,,Unknown voice,opaque\r\nActor,,Owned,opaque\r\n'
               b'Choice,,Branch,opaque\r\n,,No assumed voice,opaque')
        doc = self.codec.parse(raw, config)
        self.assertEqual([u.speaker for u in doc.units], ['Actor', 'Actor', None, None, 'Actor', None, None])
        out = self.codec.render(doc, {'row-000003': 'Changed continuation'}, config)
        self.assertEqual(self.codec.parse(out, config).units[1].speaker, 'Actor')
        self.assertEqual(out, raw.replace(b'Continuation', b'Changed continuation'))

    def test_empty_and_equal_exports_preserve_all_original_native_bytes(self):
        for raw in (RAW, b'\xef\xbb\xbf' + RAW, RAW + b'\r\n'):
            doc = self.codec.parse(raw, CONFIG)
            self.assertEqual(self.codec.render(doc, {}, CONFIG), raw)
            self.assertEqual(self.codec.render(doc, {u.key: u.source for u in doc.units}, CONFIG), raw)

    def test_edit_preserves_commands_audio_other_columns_raw_quoting_and_endings(self):
        doc = self.codec.parse(RAW, CONFIG)
        out = self.codec.render(doc, {'row-000002': 'Owned, _replacement_!'}, CONFIG)
        self.assertEqual(out, RAW.replace(b'Hello, _friend_!', b'Owned, _replacement_!'))
        fresh = self.codec.parse(out, CONFIG)
        self.assertEqual(fresh.units[0].source, 'Owned, _replacement_!')

    def test_unicode_and_csv_escaped_quotes_roundtrip_without_foreign_column_edits(self):
        raw = 'Actor,,Owned,opaque\n'.encode()
        doc = self.codec.parse(raw, CONFIG)
        target = 'Owned "żółw 日本語"'
        out = self.codec.render(doc, {'row-000001': target}, CONFIG)
        self.assertEqual(out, 'Actor,,"Owned ""żółw 日本語""",opaque\n'.encode())
        self.assertEqual(self.codec.parse(out, CONFIG).units[0].source, target)

    def test_control_and_underscore_loss_or_injection_refuses(self):
        raw = b'Actor,,"Owned _value_ {name} %s",opaque\r\n'
        doc = self.codec.parse(raw, CONFIG)
        for target in ('Owned value {name} %s', 'Owned _value_ {other} %s', 'Owned _value_ {name} %d',
                       'Owned _value_ {name} %s\n', 'Owned __value__ {name} %s'):
            with self.subTest(target=target), self.assertRaises(FormatError):
                self.codec.render(doc, {'row-000001': target}, CONFIG)

    def test_ambiguous_markup_is_opaque_and_cannot_be_updated_by_row_key(self):
        raw = b'Actor,,"Owned _odd",opaque\r\nActor,,"Owned %(group)",opaque\r\n'
        doc = self.codec.parse(raw, CONFIG)
        self.assertFalse(doc.units)
        self.assertEqual(len(doc.diagnostics), 2)
        self.assertEqual(self.codec.render(doc, {}, CONFIG), raw)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'row-000001': 'Owned'}, CONFIG)

    def test_invalid_config_native_schema_unicode_and_controls_refuse(self):
        for config in (None, [], {}, dict(CONFIG, field_count=True), dict(CONFIG, neutral_roles=['Other']),
                       dict(CONFIG, roles=['Actor', 'Actor']), dict(CONFIG, text_column=0)):
            with self.subTest(config=config), self.assertRaises(FormatError):
                self.codec.parse(RAW, config)
        for raw in (b'Actor,,wrong-width\n', b'Actor,,bad\xff,opaque', b'Actor,,bad\x00,opaque'):
            with self.subTest(raw_length=len(raw)), self.assertRaises(FormatError):
                self.codec.parse(raw, CONFIG)

    def test_caller_callbacks_cannot_swap_in_a_coherent_other_document(self):
        doc = self.codec.parse(RAW, CONFIG)
        other = self.codec.parse(RAW.replace(b'Hello, _friend_!', b'Other, _source_!'), CONFIG)
        class CoherentSwap(dict):
            def items(self):
                for field in ('raw', 'units', 'state', 'diagnostics'):
                    object.__setattr__(doc, field, getattr(other, field))
                return super().items()
        with self.assertRaises(FormatError):
            self.codec.render(doc, CoherentSwap(), CONFIG)

    def test_mutated_or_foreign_snapshot_and_target_values_refuse(self):
        doc = self.codec.parse(RAW, CONFIG)
        object.__setattr__(doc.units[0], 'source', 'Mutated')
        with self.assertRaises(FormatError):
            self.codec.render(doc, {}, CONFIG)
        doc = self.codec.parse(RAW, CONFIG)
        for target in ('', '   ', '\ufeffbad', 'bad\x7f', '\ud800', None):
            with self.subTest(target_type=type(target).__name__), self.assertRaises(FormatError):
                self.codec.render(doc, {'row-000002': target}, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'row-000001': 'New command'}, CONFIG)

    def test_config_callbacks_and_source_recipe_changes_refuse(self):
        doc = self.codec.parse(RAW, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {}, dict(CONFIG, roles=['Command']))

    def test_internal_configuration_rejects_foreign_mapping_without_invoking_it(self):
        doc = self.codec.parse(RAW, CONFIG)
        called = []
        class Foreign(dict):
            def items(self):
                called.append(True)
                raise AssertionError('Foreign internal state was evaluated')
        original = doc.state
        object.__setattr__(doc, 'state', Snapshot(original.text, original.bom, original.spans, Foreign(CONFIG)))
        with self.assertRaises(FormatError):
            self.codec.render(doc, {}, CONFIG)
        self.assertEqual(called, [])

    def test_mutating_configuration_callback_cannot_change_captured_column(self):
        doc = self.codec.parse(RAW, CONFIG)
        other_config = dict(CONFIG, text_column=1)
        other = self.codec.parse(RAW, other_config)
        class ReplaceDuringCapture(dict):
            def items(self):
                for field in ('raw', 'units', 'state', 'diagnostics'):
                    object.__setattr__(doc, field, getattr(other, field))
                return other_config.items()
        with self.assertRaises(FormatError):
            self.codec.render(doc, {}, ReplaceDuringCapture(CONFIG))

    def test_registration_uses_only_namespaced_providers_without_profile_or_io(self):
        ctx = PluginContext('vn_zachtronics_text')
        setup(ctx)
        self.assertEqual(set(ctx.formats), {
            self.codec.format_id,
            'vn_zachtronics_text:eliza-correspondence',
            'vn_zachtronics_text:eliza-ui-lookup',
            'vn_zachtronics_text:eliza-chapter-menu',
            'vn_zachtronics_text:eliza-safe-role-continuations',
            'vn_zachtronics_text:eliza-typed-location-agitation',
            'vn_zachtronics_text:eliza-typed-and-visibility-roles',
            'vn_zachtronics_text:eliza-scoped-ui-literal-cells',
            'vn_zachtronics_text:eliza-frja-cumulative-story',
            'vn_zachtronics_text:eliza-frja-cumulative-ui',
            'vn_zachtronics_text:eliza-frja-cumulative-held-voice-story',
        })
        self.assertEqual(set(ctx.archive_codecs), {'vn_zachtronics_text:loose',
                                                  'vn_zachtronics_text:packedfont-atlas'})
        self.assertEqual(set(ctx.image_codecs), {'vn_zachtronics_text:tex1002',
                                                'vn_zachtronics_text:packedfont-page'})
        self.assertFalse(ctx.game_profiles)

    def test_public_validator_accepts_json_lists_and_internal_tuple_equivalent(self):
        validate_configuration(self.codec, CONFIG)
        self.codec.validate_config(CONFIG)
        self.codec.validate_config(dict(CONFIG, roles=tuple(CONFIG['roles']), neutral_roles=tuple(CONFIG['neutral_roles'])))
        for invalid in (None, {}, dict(CONFIG, field_count=True), dict(CONFIG, roles=['Actor', 'Actor'])):
            with self.assertRaises(FormatError):
                self.codec.validate_config(invalid)


if __name__ == '__main__':
    unittest.main(verbosity=2)
