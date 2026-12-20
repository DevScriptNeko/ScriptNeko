# SPDX-License-Identifier: GPL-3.0-only
"""Bound validation work when native or target strings are heavily aliased."""
import struct
import unittest
from unittest.mock import patch

from plugins.vn_bgi import scenario
from scriptneko.sdk import FormatError
from tests.test_rewrite_bgi_grammar import compiled
from tests.test_rewrite_bgi_scenario import PLAIN, fixture


class BgiProjectionLimitTests(unittest.TestCase):
    def setUp(self):
        self.adapter = scenario.BgiScenario()

    def test_aliased_messages_charge_repeated_characters_before_rescanning(self):
        message = 'M' * 40
        raw, metadata = fixture([message, message])
        addresses = [struct.unpack_from('<i', raw, offset)[0] for offset in metadata['operands']]
        self.assertEqual(len(set(addresses)), 1)
        with patch.object(scenario, 'MAX_PROJECTED_CHARACTERS', 64), \
                patch.object(scenario, '_literal', wraps=scenario._literal) as literal, \
                self.assertRaises(FormatError) as caught:
            self.adapter.parse(raw, PLAIN)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')
        self.assertEqual(sum(call.args == (message,) for call in literal.call_args_list), 1)

    def test_short_repeated_names_share_the_aggregate_projection_budget(self):
        raw, _ = compiled([(3, ('Name' * 10,)), (3, ('Message.',)), (0x140, ()), (0x1b, ())])
        with patch.object(scenario, 'MAX_PROJECTED_CHARACTERS', 32), \
                patch.object(scenario, '_literal', wraps=scenario._literal) as literal, \
                self.assertRaises(FormatError) as caught:
            self.adapter.parse(raw, PLAIN)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')
        self.assertEqual([call.args[0] for call in literal.call_args_list], ['Message.'])

    def test_overlong_speaker_is_never_scanned_or_exposed(self):
        name = 'N' * 257
        raw, _ = compiled([(3, (name,)), (3, ('Owned message.',)), (0x140, ()), (0x1b, ())])
        with patch.object(scenario, '_literal', wraps=scenario._literal) as literal:
            document = self.adapter.parse(raw, PLAIN)
        self.assertIsNone(document.units[0].speaker)
        self.assertFalse(any(call.args == (name,) for call in literal.call_args_list))
        self.assertEqual(self.adapter.render(document, {}, PLAIN), raw)

    def test_aggregate_targets_refuse_before_scanning_the_excess_entry(self):
        raw, _ = fixture(['First.', 'Second.'])
        document = self.adapter.parse(raw, PLAIN)
        first, excess = 'A' * 40, 'B' * 40
        targets = {document.units[0].key: first, document.units[1].key: excess}
        with patch.object(scenario, 'MAX_TRANSLATION_CHARACTERS', 64), \
                patch.object(scenario, '_literal', wraps=scenario._literal) as literal, \
                self.assertRaises(FormatError) as caught:
            self.adapter.render(document, targets, PLAIN)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')
        self.assertTrue(any(call.args == (first,) for call in literal.call_args_list))
        self.assertFalse(any(call.args == (excess,) for call in literal.call_args_list))

    def test_single_long_target_refuses_before_literal_or_token_scans(self):
        raw, _ = fixture(['Owned.'])
        document = self.adapter.parse(raw, PLAIN)
        target = 'T' * 65
        with patch.object(scenario, 'MAX_TRANSLATION_CHARACTERS', 64), \
                patch.object(scenario, '_literal', wraps=scenario._literal) as literal, \
                self.assertRaises(FormatError) as caught:
            self.adapter.render(document, {document.units[0].key: target}, PLAIN)
        self.assertEqual(caught.exception.diagnostic.code, 'limit')
        self.assertFalse(any(call.args == (target,) for call in literal.call_args_list))


if __name__ == '__main__':
    unittest.main()
