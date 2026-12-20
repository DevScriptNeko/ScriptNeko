"""Differential lexical budgets against the frozen character-by-character scanner."""
import codecs
import json
import random
import unittest
from unittest.mock import patch

from scriptneko.formats import json_format, json_mapping
from scriptneko.formats.builtins import default_registry
from scriptneko.formats.contracts import FormatError


# Frozen pre-optimization reference from accepted da7f release. Its deliberately
# different character-by-character traversal checks exact malformed-input and
# budget outcomes without depending on a saved release/artifact at test time.
def reference_preflight(text):
    """Bound depth and JSON value/container nodes before allocating the tree.

    Object keys label nodes rather than count as additional values. This keeps
    the existing 100000-unit capacity useful for normal id/text records.
    """
    depth = nodes = 0
    quoted = escaped = atom = False
    for position, character in enumerate(text):
        if quoted:
            if escaped:
                escaped = False
            elif character == '\\':
                escaped = True
            elif character == '"':
                quoted = False
                following = position + 1
                while following < len(text) and text[following].isspace():
                    following += 1
                if following == len(text) or text[following] != ':':
                    nodes += 1
                    if nodes > json_mapping.MAX_JSON_NODES:
                        json_mapping.failure(f'JSON exceeds {json_mapping.MAX_JSON_NODES} value/container nodes', '', 'limit')
            continue
        if character == '"':
            quoted, atom = True, False
        elif character in '[{':
            depth += 1
            nodes += 1
            atom = False
            if depth > json_mapping.MAX_JSON_DEPTH:
                json_mapping.failure('JSON nesting exceeds 128 levels', '', 'limit')
        elif character in ']}':
            depth -= 1
            atom = False
        elif character.isspace() or character in ',:':
            atom = False
        elif not atom:
            nodes += 1
            atom = True
        if nodes > json_mapping.MAX_JSON_NODES:
            json_mapping.failure(f'JSON exceeds {json_mapping.MAX_JSON_NODES} value/container nodes', '', 'limit')


def outcome(operation):
    try:
        result = operation()
    except FormatError as error:
        return ('error', error.diagnostic.code, error.diagnostic.message, error.diagnostic.location)
    return ('ok', result)


class JsonPreflightTests(unittest.TestCase):
    def compare(self, text, *, nodes=1000000, depth=128):
        with patch.object(json_mapping, 'MAX_JSON_NODES', nodes), patch.object(json_mapping, 'MAX_JSON_DEPTH', depth):
            self.assertEqual(outcome(lambda: json_mapping.preflight_json(text)),
                             outcome(lambda: reference_preflight(text)), repr(text[:120]))

    def test_key_value_quotes_escapes_whitespace_and_inert_brackets(self):
        values = ['', 'ordinary text', '[{}]' * 200, '\\', '"', '\\"', '\\\\"',
                  'line\nnext\tvalue', 'Zażółć 猫 日本語', '\x00', '\ud800']
        for value in values:
            for whitespace in ('', ' ', '\t\n\r', '\u00a0'):
                text = '{' + json.dumps(value) + whitespace + ':' + json.dumps(value) + '}'
                for nodes in (0, 1, 2, 3):
                    with self.subTest(value=repr(value[:20]), whitespace=repr(whitespace), nodes=nodes):
                        self.compare(text, nodes=nodes)

    def test_exact_depth_and_value_node_boundaries(self):
        for depth in (1, 4, 128):
            for actual in (depth - 1, depth, depth + 1):
                self.compare('[' * actual + '"{not depth}"' + ']' * actual, depth=depth)
        for limit in (0, 1, 4, 16):
            for count in (max(0, limit - 1), limit, limit + 1):
                for value in ('null', '"text"', '{}', '[]'):
                    self.compare('[' + ','.join([value] * count) + ']', nodes=limit)
        self.assertEqual(outcome(lambda: json_mapping.preflight_json('[' * 129 + '0' + ']' * 129))[1], 'limit')

    def test_unterminated_and_malformed_strings_preserve_budget_error_precedence(self):
        cases = ['"', '"ordinary', '"\\', '"\\"', '"\\\\', '"\\x"', '"control\x00"',
                 '{"x"', '{"x" : ', '{"x" "y"}', '}{["ordinary', '[true false', '[NaN,Infinity]',
                 '{"a":"x","a":"y"}', '["x"\u00a0,"y"]', '["\ud800"]']
        for text in cases:
            for nodes in (0, 1, 3, 8):
                with self.subTest(text=repr(text), nodes=nodes):
                    self.compare(text, nodes=nodes, depth=4)
        long = 'ordinary{[}' * 10000
        for ending in ('', '\\', '\\"', '"', '" : [0,1,2]'):
            self.compare('"' + long + ending, nodes=1)

    def test_deterministic_mixed_lexical_corpus_matches_frozen_scanner(self):
        rng = random.Random(0xDA7F)
        fragments = ['{', '}', '[', ']', ':', ',', ' ', '\t', '\n', '\u00a0', '"', '\\',
                     '\\"', '\\\\', 'null', 'true', 'false', '0', '-12.5e+2', 'NaN',
                     'ordinary source text', '猫', '\ud800', '\x00']
        corpus = [''.join(rng.choice(fragments) for _ in range(rng.randrange(1, 45))) for _ in range(1500)]
        for index, text in enumerate(corpus):
            with self.subTest(case=index):
                self.compare(text, nodes=(0, 1, 4, 16, 1000000)[index % 5], depth=(1, 4, 128)[index % 3])

    def test_long_backslash_parity_and_escaped_quote_chains_match_old_scanner(self):
        for count in (0, 1, 2, 3, 4, 127, 128, 1023, 1024, 8191, 8192):
            for tail in ('', '"', '" : [0,1]', '"unterminated\\', '"\\q"'):
                for nodes in (1, 4):
                    with self.subTest(backslashes=count, tail=repr(tail), nodes=nodes):
                        self.compare('"ordinary' + '\\' * count + tail, nodes=nodes)
        for count in (1, 2, 64, 4096):
            for tail in ('', '"', '\\', '" : [0,1]'):
                self.compare('"' + '\\"' * count + tail, nodes=4)

    def test_quoted_search_and_index_work_is_linear_on_adversarial_text(self):
        class CountedText(str):
            def __new__(cls, value):
                instance = super().__new__(cls, value)
                instance.search_work = instance.index_work = instance.searches = 0
                return instance

            def find(self, value, start=0):
                result = super().find(value, start)
                self.search_work += (len(self) if result < 0 else result + 1) - start
                self.searches += 1
                return result

            def __getitem__(self, index):
                self.index_work += 1
                return super().__getitem__(index)

        for size in (128, 1024, 8192):
            for body in ('ordinary source ' * size, '\\' * size, '\\"' * size,
                         '\\folder\\next\\' * size):
                for tail in ('', '"', '" : [0,1]'):
                    text = CountedText('"' + body + tail)
                    self.assertEqual(outcome(lambda: json_mapping.preflight_json(text)),
                                     outcome(lambda: reference_preflight(str(text))))
                    self.assertGreater(text.searches, 0)
                    # Disjoint forward search spans plus adjacent slash runs;
                    # closing-quote lookahead and ordinary indexing add O(n).
                    self.assertLessEqual(text.search_work + text.index_work, 6 * len(text) + 32)

    def test_canonical_parser_valid_results_and_exact_failures_match_old_preflight(self):
        registry = default_registry()
        config = dict(mapping=dict(records=['rows', {'each': True}],
            id=dict(mode='field', value=dict(pointer='/id')), sources=[dict(pointer='/text')], targets=['/target']))
        good = json.dumps(dict(rows=[dict(id='one', text='Source {name}\n猫', target='')], metadata='keep')).encode()
        samples = [good, codecs.BOM_UTF16_LE + good.decode().encode('utf-16-le'),
                   b'{"rows":[],"rows":[]}', b'{"rows":[{"id":"one","text":"bad\\q"}]}',
                   b'{"rows":[{"id":"one","text":"\\ud800"}]}',
                   b'{"rows":[{"id":"one","text":false}]}',
                   b'{"opaque":"\\ud800","rows":[{"id":"one","text":"ok"}]}',
                   b'{"rows":[{"id":"one","text":"ok","target":3}]}',
                   b'{"rows":[{"id":"one","text":"ok"}],"n":1e400}', b'[' * 129 + b'0' + b']' * 129]
        def parsed(raw, preflight):
            with patch.object(json_format, 'preflight_json', preflight):
                document = registry.parse('json', raw, config)
            references = {key: (value.record, value.source, value.destination, value.target_field)
                          for key, value in document.state.references.items()}
            return document.units, document.diagnostics, references, document.raw
        for raw in samples:
            with self.subTest(raw=repr(raw[:100])):
                self.assertEqual(outcome(lambda: parsed(raw, json_mapping.preflight_json)),
                                 outcome(lambda: parsed(raw, reference_preflight)))


if __name__ == '__main__':
    unittest.main()
