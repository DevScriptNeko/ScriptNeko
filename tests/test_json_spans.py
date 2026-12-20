"""Public inert JSON spans, immutable graphs and allocation budgets."""
import unittest
from unittest.mock import patch

import scriptneko.sdk as sdk
from scriptneko.formats import json_spans
from scriptneko.sdk import FormatError, JsonNode, json_field, json_literal, parse_json_spans


class JsonSpanTests(unittest.TestCase):
    def test_public_symbols_and_exact_string_offsets(self):
        self.assertIs(sdk.JsonNode, JsonNode)
        self.assertIs(sdk.parse_json_spans, parse_json_spans)
        text = ' \n{"escaped":"\\u65e5\\ud83c\\udfae", "array":[true,false,null,-0.10E+009]}\t'
        node = parse_json_spans(text)
        self.assertEqual(node.kind, 'object')
        literal = json_field(node, 'escaped')
        self.assertEqual(json_literal(literal), '日🎮')
        self.assertEqual(text[literal.start:literal.end], '"\\u65e5\\ud83c\\udfae"')
        values = json_field(node, 'array').value
        self.assertEqual([n.value for n in values], [True, False, None, '-0.10E+009'])
        self.assertEqual([n.kind for n in values], ['boolean', 'boolean', 'null', 'number'])
        self.assertIsNone(json_field(None, 'missing'))
        self.assertIsNone(json_field(literal, 'missing'))
        self.assertIsNone(json_literal(node))
        with self.assertRaises(FormatError):
            json_field(node, [])
        with self.assertRaises(TypeError):
            node.value['added'] = literal
        self.assertIs(type(json_field(node, 'array').value), tuple)

    def test_numbers_are_lexical_data_without_float_or_integer_evaluation(self):
        huge = '9' * 10000
        for text in (huge, '1e' + huge, '-0', '0.000E-99999999999999'):
            value = parse_json_spans(text)
            self.assertEqual((value.kind, value.value), ('number', text))

    def test_strict_json_and_no_executable_expression_or_duplicate_keys(self):
        for text in ('', ' ', '{"a":1,"a":2}', '{"a":1,"\\u0061":2}', '{"a":1,}', '[1,]',
                     '{a:1}', 'NaN', 'Infinity', '-Infinity', '01', '1.', '+1', 'undefined', 'true false',
                     'require("fs")', '({})', '{}; attack()', '/*comment*/{}', '["\\x01"]', '"\\ud800"', '"\ud800"'):
            with self.subTest(text=text), self.assertRaises(FormatError):
                parse_json_spans(text)
        for value in (b'{}', None, {}, [], 17):
            with self.assertRaises(FormatError):
                parse_json_spans(value)

    def test_depth_nodes_keys_decoded_strings_and_utf8_byte_budgets(self):
        cases = [('MAX_DEPTH', 2, '[[[[]]]]'), ('MAX_NODES', 3, '{"a":0,"b":0}'),
                 ('MAX_KEY_BYTES', 2, '{"日本":0}'), ('MAX_STRING_BYTES', 3, '"日本"'),
                 ('MAX_BYTES', 8, '"🎮🎮"'), ('MAX_BYTES', 8, ' ' * 9)]
        for field, limit, text in cases:
            with self.subTest(field=field), patch.object(json_spans, field, limit), self.assertRaises(FormatError) as error:
                parse_json_spans(text)
            self.assertEqual(error.exception.diagnostic.code, 'limit')
        with patch.object(json_spans, 'MAX_BYTES', 32), self.assertRaises(FormatError):
            parse_json_spans('["' + '\\u65e5' * 20 + '"]')


if __name__ == '__main__':
    unittest.main()
