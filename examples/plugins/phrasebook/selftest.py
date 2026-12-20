"""Run with the host venv; no Flask factory, manager, private imports or SQL."""
import unittest
from scriptneko.sdk import PluginContext, TranslationRequest, FormatError, PluginError
from scriptneko.sdk.testing import exercise
from plugin import setup, Messages

RAW = b'{ "messages": {"greeting": {"source": "Hello", "speaker": "A"}}, "metadata": [42] }\n'


class AuthorTests(unittest.TestCase):
    def setUp(self):
        self.context = PluginContext('phrasebook')
        setup(self.context)

    def test_provider_and_format_through_public_harness(self):
        result = exercise(self.context,
            request=TranslationRequest('', 'greeting::NEUTRAL_CONTEXT::Hello', 'a'*32, 'a.phrasebook', 'test'),
            formats=[('phrasebook:messages', RAW, {}, {'greeting': ''})])
        self.assertEqual(result[0].text, 'greeting::Cześć')
        self.assertIn(b'"speaker": "A"', result[1])
        self.assertIn(b'42', result[1])

    def test_repeated_render_does_not_mutate_snapshot(self):
        adapter = Messages()
        document = adapter.parse(RAW, {})
        self.assertEqual(adapter.render(document, {}, {}), RAW)
        first = adapter.render(document, {'greeting': 'One'}, {})
        adapter.render(document, {'greeting': 'Two'}, {})
        self.assertEqual(adapter.render(document, {'greeting': 'One'}, {}), first)
        self.assertEqual(document.raw, RAW)

    def test_bad_input_and_unknown_phrase_are_explicit_errors(self):
        for raw in (b'[]', b'{"messages":[]}', b'{"messages":{"a":{},"a":{}}}', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                Messages().parse(raw, {})
        for text, locale in [('Unknown', 'pl'), ('Hello', 'fr')]:
            request = TranslationRequest('', 'a::N::' + text, 'a'*32, 'a.phrasebook', 'test', target_locale=locale)
            with self.assertRaises(PluginError):
                exercise(self.context, request=request)


if __name__ == '__main__':
    unittest.main()
