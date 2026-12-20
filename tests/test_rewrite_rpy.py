"""Owned RPY source fixtures; no game source, runtime, RPYC or network."""
from dataclasses import replace
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.plugin import setup
from plugins.vn_renpy_container.scenario import RpySourceLiterals, VARIANT
from scriptneko.sdk import Cancellation, FormatError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT, 'characters': ['a', 'b']}


def fixture(text):
    return text.encode('utf-8')


class RpyTests(unittest.TestCase):
    def setUp(self):
        self.codec = RpySourceLiterals()
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No requests')))

    def parse(self, raw, config=CONFIG):
        return self.codec.parse(raw, config)

    def render(self, document, translations, config=CONFIG):
        return self.codec.render(document, translations, config)

    def test_contexts_and_exact_noop(self):
        raw = fixture('''# Owned comment
define a = Character("Opaque character name")
"Opaque top-level literal"
label owned:
    a "Owned speech" # preserve comment
    "Owned narration"
    unknown "Opaque unknown statement"
    if owned_condition:
        b 'Owned conditional'
    menu:
        "Owned menu caption"
        "Owned choice":
            "Owned choice body"
translate polish owned_translation:
    a "Owned translated speech"
translate polish strings:
    old "Opaque source anchor"
    new "Owned translated string"
''')
        document = self.parse(raw)
        self.assertEqual([unit.source for unit in document.units], [
            'Owned speech', 'Owned narration', 'Owned conditional', 'Owned menu caption',
            'Owned choice', 'Owned choice body', 'Owned translated speech', 'Owned translated string'])
        self.assertEqual([unit.speaker for unit in document.units], ['a', None, 'b', None, None, None, 'a', None])
        self.assertEqual(self.render(document, {}), raw)
        self.assertEqual(self.render(document, {unit.key: unit.source for unit in document.units}), raw)
        result = self.render(document, {document.units[0].key: 'Owned longer speech with Unicode 日本語'})
        self.assertIn(b'# preserve comment', result)
        self.assertIn(b'old "Opaque source anchor"', result)
        self.assertEqual(self.parse(result).units[1:], document.units[1:])

    def test_python_atl_screen_unknown_and_translate_python_are_opaque(self):
        raw = fixture('''init python:
    "Opaque python docstring"
    a "Opaque invalid Python"
screen owned():
    "Opaque screen text"
label owned:
    python:
        "Opaque Python literal"
        if anything:
            "Opaque nested literal"
    show owned:
        "Opaque ATL literal"
    custom:
        "Opaque custom literal"
        menu:
            "Opaque choice":
                "Opaque nested custom"
    "Owned visible narration"
translate polish python:
    "Opaque translation Python"
translate polish style:
    "Opaque translation style"
''')
        self.assertEqual([unit.source for unit in self.parse(raw).units], ['Owned visible narration'])

    def test_multiline_triple_backslash_and_expression_payloads_are_opaque(self):
        raw = fixture('''label owned:
    a """Opaque multiline
    "Opaque apparent narration"
    """
    $ owned = (
        "Opaque expression"
    )
    $ owned = \\
        "Opaque continuation"
    a r"Opaque raw literal"
    a `Opaque backtick literal`
    a "Opaque concatenation" "second"
    a "Opaque tail" with owned_transition
    "Owned visible narration"
''')
        document = self.parse(raw)
        self.assertEqual([unit.source for unit in document.units], ['Owned visible narration'])
        self.assertEqual(self.render(document, {}), raw)

    def test_unterminated_or_malformed_lexical_source_never_reactivates_literals(self):
        for malformed in ('    $ broken = "unterminated\n', '    $ broken = (]\n', '    $ broken = \\bad\n'):
            raw = fixture('label owned:\n' + malformed + '    "Opaque apparent narration"\n')
            self.assertFalse(self.parse(raw).units)

    def test_renpy_escape_whitespace_rules_and_quote_preservation(self):
        raw = fixture('label owned:\n    a "Owned  words\\nnext\\  space\\u0041"\n'
                      "    b 'Owned \\'quote\\' and \\\\slash'\n")
        document = self.parse(raw)
        self.assertEqual([unit.source for unit in document.units], ['Owned words\nnext spaceA', "Owned 'quote' and \\slash"])
        target = '  Owned   "quotes" and \\slash\nnew\tline\u00a0\u2028  '
        output = self.render(document, {document.units[0].key: target})
        self.assertEqual(self.parse(output).units[0].source, target)
        self.assertEqual(output.count(b'\n'), raw.count(b'\n'))
        self.assertIn(b"    b 'Owned ", output)

    def test_tags_interpolation_and_literal_escape_tokens_are_protected(self):
        raw = fixture('label owned:\n    a "{b}Owned [person!q]{/b} \\{literal \\[bracket \\%percent"\n')
        document = self.parse(raw)
        source = document.units[0].source
        self.assertEqual(source, '{b}Owned [person!q]{/b} {{literal [[bracket %%percent')
        target = '{b}Owned new [person!q]{/b} {{literal [[bracket %%percent'
        self.assertEqual(self.parse(self.render(document, {document.units[0].key: target})).units[0].source, target)
        for target in ('Owned', '{i}Owned [person!q]{/b} {{literal [[bracket %%percent',
                       '{b}Owned [other!q]{/b} {{literal [[bracket %%percent',
                       '{/b}Owned [person!q]{b} {{literal [[bracket %%percent', source + '{new}'):
            with self.subTest(target=target), self.assertRaises(FormatError):
                self.render(document, {document.units[0].key: target})

    def test_empty_targets_retain_tokens_and_later_physical_keys(self):
        raw = fixture('label owned:\n    a "{b}Owned{/b} [person]"\n    "Owned later"\n')
        document = self.parse(raw)
        output = self.render(document, {document.units[0].key: ''})
        reopened = self.parse(output)
        self.assertEqual(reopened.units, document.units[1:])
        self.assertIn(b'"{b}{/b}[person]"', output)
        self.assertEqual(len(reopened.diagnostics), 1)
        self.assertEqual(self.render(document, {unit.key: '' for unit in document.units}).count(b'\n'), raw.count(b'\n'))

    def test_blank_control_only_malformed_and_complex_interpolation_omitted(self):
        raw = fixture('label owned:\n    ""\n    "{b}{/b}"\n    "Owned [items[0]]"\n'
                      '    "Owned {broken"\n    "Owned %(legacy)s"\n    "Owned visible"\n')
        document = self.parse(raw)
        self.assertEqual([unit.source for unit in document.units], ['Owned visible'])
        self.assertEqual(len(document.diagnostics), 5)

    def test_escaped_surrogates_and_binary_controls_remain_opaque(self):
        raw = b'label owned:\n    a "Owned \\uD800"\n    a "Owned \\uDFFF"\n    a "Owned \\u0000"\n    "Owned later"\n'
        document = self.parse(raw)
        self.assertEqual([unit.source for unit in document.units], ['Owned later'])
        self.assertEqual(len(document.diagnostics), 3)
        self.assertEqual(self.render(document, {}), raw)

    def test_translation_strings_require_same_indent_old_new_pair(self):
        raw = fixture('''translate polish strings:
    new "Opaque unpaired new"
    old "Opaque old one"
    old "Opaque old two"
    # A comment between the anchor and target is retained.
    new "Owned paired new"
    old "Opaque unmatched old"
    custom_statement
    new "Opaque after unknown"
    old "Opaque last old"
        new "Opaque wrong indentation"
''')
        self.assertEqual([unit.source for unit in self.parse(raw).units], ['Owned paired new'])

    def test_comment_and_escaped_quote_cannot_inject_statements_or_new_lines(self):
        raw = fixture('label owned:\n    a "Owned # literal" # untouched\n    "Owned later"\n')
        document = self.parse(raw)
        target = 'Owned "\\\nlabel injected:\n    $ dangerous() # still literal'
        output = self.render(document, {document.units[0].key: target})
        self.assertEqual(output.count(b'\n'), raw.count(b'\n'))
        self.assertEqual(self.parse(output).units[0].source, target)
        self.assertTrue(output.endswith(b' # untouched\n    "Owned later"\n'))

    def test_bom_crlf_unicode_growth_preserves_outside_bytes(self):
        raw = b'\xef\xbb\xbf' + fixture('label owned:\r\n    a "Owned 日本語" # owned\r\n    "Owned later"\r\n')
        document = self.parse(raw)
        span = document.state.spans[0]
        output = self.render(document, {document.units[0].key: 'Owned tłumaczenie ' * 100})
        self.assertEqual(output[:span.start], raw[:span.start])
        self.assertTrue(output.endswith(raw[span.stop:]))
        self.assertEqual(output.count(b'\r\n'), 3)
        self.assertEqual(self.parse(output).units[1], document.units[1])

    def test_config_encoding_limits_and_cancellation_fail_closed(self):
        for config in ({}, {'variant': VARIANT}, {'variant': VARIANT, 'characters': ['a', 'a']},
                       {'variant': VARIANT, 'characters': ['voice']}, {'variant': VARIANT, 'characters': ['a.x']},
                       {'variant': VARIANT, 'characters': ['a'], 'guess': True}):
            with self.subTest(config=config), self.assertRaises(FormatError):
                self.parse(b'', config)
        for raw in (b'\xff\xfe', b'label owned:\n\x00', b'label owned:\r', b'label owned:\n\t"Opaque"\n'):
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                self.parse(raw)
        with patch('plugins.vn_renpy_container.scenario.MAX_BYTES', 4), self.assertRaises(FormatError):
            self.parse(b'label owned:\n')
        cancellation = Cancellation(lambda: True)
        with self.assertRaises(PluginError) as caught:
            RpySourceLiterals(cancellation).parse(b'', CONFIG)
        self.assertEqual(caught.exception.code, 'cancelled')

    def test_canonical_snapshot_rejects_replaced_spans_and_units(self):
        raw = fixture('label owned:\n    a "Owned first"\n    "Owned second"\n')
        document = self.parse(raw)
        span = replace(document.state.spans[0], start=document.state.spans[1].start,
                       stop=document.state.spans[1].stop)
        mutations = [replace(document, state=replace(document.state, spans=(span,) + document.state.spans[1:])),
                     replace(document, units=(replace(document.units[0], source='Forged'),) + document.units[1:]),
                     replace(document, format_id='foreign:rpy'),
                     replace(document, raw=raw.replace(b'first', b'other'))]
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(FormatError):
                self.render(mutation, {document.units[0].key: 'Owned new'})
        with self.assertRaises(FormatError):
            self.render(document, {'line-999999': 'Owned new'})
        for value in (None, '\0', '\r', '\ud800'):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.render(document, {document.units[0].key: value})

    def test_synthetic_random_literals_roundtrip_without_runtime(self):
        rng = random.Random(8675309)
        document = self.parse(b'label owned:\n    a "Owned first"\n    "Owned last"\n')
        for _ in range(100):
            target = 'Owned ' + ''.join(rng.choice('abc 日本語\"\'\\\n  #$:') for _ in range(rng.randrange(1, 100)))
            output = self.render(document, {document.units[0].key: target})
            self.assertEqual(self.parse(output).units[0].source, target)

    def test_public_setup_manifest_and_empty_harness(self):
        context = PluginContext('vn_renpy_container')
        setup(context)
        raw = b'label owned:\n    a "{b}Owned{/b}"\n    "Owned later"\n'
        document = self.parse(raw)
        result = exercise(context, formats=[(self.codec.format_id, raw, CONFIG,
                           {document.units[0].key: '', document.units[1].key: 'Owned new'})])
        self.assertEqual(len(result), 1)
        path = Path(__file__).resolve().parents[1] / 'plugins/engines/vn_renpy_container/plugin.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(manifest['version'], '1.105.0')
        self.assertFalse(manifest['enabled_by_default'])
        validate_manifest(manifest)
        self.assertTrue({self.codec.format_id, 'vn_renpy_container:rpyc'}.issubset(manifest['formats']))
        fields = ('formats', 'archive_codecs', 'image_codecs', 'package_codecs')
        self.assertCountEqual(manifest['capabilities'], fields)
        for field in fields:
            with self.subTest(field=field):
                self.assertCountEqual(manifest[field], getattr(context, field))


if __name__ == '__main__':
    unittest.main()
