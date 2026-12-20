# SPDX-License-Identifier: GPL-3.0-only
"""Safe import categories retain HTTP codes without exposing SDK prose to UI."""
import unittest
from unittest.mock import Mock

from scriptneko.formats import FormatError
from scriptneko.services.document_imports import DocumentImports
from scriptneko.services.edits import Actor, EditError


class ImportDiagnosticTests(unittest.TestCase):
    def test_format_categories_are_stable_and_do_not_expose_sdk_diagnostics(self):
        for diagnostic, code, category in [('syntax', 'invalid', 'format'), ('limit', 'too_large', 'limit'),
                ('encoding', 'invalid', 'encoding'), ('unrecognized-native-code', 'invalid', 'format')]:
            with self.subTest(diagnostic=diagnostic):
                def fail():
                    raise FormatError(diagnostic, 'Private SDK English detail', 'private/native/path')
                with self.assertRaises(EditError) as caught:
                    DocumentImports.call(fail)
                self.assertEqual((caught.exception.code, caught.exception.current), (code, {'import_code': category}))
                self.assertNotIn('Private SDK', str(caught.exception))

    def test_storage_and_configuration_categories_keep_existing_status_codes(self):
        for error, code, category in [(OSError('private path'), 'unavailable', 'storage'),
                (ValueError('private selector'), 'invalid', 'configuration')]:
            def fail():
                raise error
            with self.subTest(code=code), self.assertRaises(EditError) as caught:
                DocumentImports.call(fail)
            self.assertEqual((caught.exception.code, caught.exception.current), (code, {'import_code': category}))

    def test_sync_preserves_original_selector_and_safe_category_for_each_failed_source(self):
        transfer = Mock()
        transfer.preview.side_effect = FormatError('encoding', 'Private detail')
        service = DocumentImports(transfer, Mock(), Mock())
        result = service.sync(Actor(1), 'owned-project', {'sources': [{'document_id': 'first'}, {'document_id': 'second'}]})
        self.assertEqual([item['source'] for item in result['results']], [{'document_id': 'first'}, {'document_id': 'second'}])
        self.assertTrue(all(item['import_code'] == 'encoding' for item in result['results']))
        transfer.apply.assert_not_called()

    def test_ambiguous_recipe_keeps_explicit_recipe_choice_protocol(self):
        def fail():
            raise FormatError('ambiguous_recipe', 'Private detail', '["owned-a", "owned-b"]')
        with self.assertRaises(EditError) as caught:
            DocumentImports.call(fail)
        self.assertEqual((caught.exception.code, caught.exception.current), ('ambiguous_recipe', {'recipes': ['owned-a', 'owned-b']}))

    def test_existing_authorization_and_conflict_errors_are_not_reclassified(self):
        expected = EditError('conflict', 'Known conflict', {'revision': 2})
        def fail():
            raise expected
        with self.assertRaises(EditError) as caught:
            DocumentImports.call(fail)
        self.assertIs(caught.exception, expected)
