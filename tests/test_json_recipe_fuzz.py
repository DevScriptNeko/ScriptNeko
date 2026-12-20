"""Deterministic recipe variation with independent whole-tree expectations."""

from copy import deepcopy
import json
import random
import unittest

from scriptneko.formats.builtins import default_registry
from scriptneko.formats.contracts import FormatError
from scriptneko.formats.json_mapping import pointer, validate_json_config


class JsonRecipeFuzzTests(unittest.TestCase):
    def setUp(self):
        self.registry = default_registry()
        self.random = random.Random(20261014)

    def roundtrip(self, tree, config, changes, expected):
        raw = json.dumps(tree, ensure_ascii=False).encode()
        document = self.registry.parse('json', raw, config)
        rendered = self.registry.render(document, changes, config)
        self.assertEqual(json.loads(rendered), expected)
        self.assertEqual(json.loads(document.raw), tree)
        reparsed = self.registry.parse('json', rendered, config)
        self.assertEqual([(u.key, u.source, u.speaker, u.gender, u.order) for u in document.units],
                         [(u.key, u.source, u.speaker, u.gender, u.order) for u in reparsed.units])
        self.assertEqual({u.key: u.target for u in reparsed.units if u.key in changes}, changes)
        self.assertEqual(self.registry.render(document, {}, config), raw)

    def test_random_nested_chapters_and_scene_maps_preserve_unrelated_game_data(self):
        for iteration in range(45):
            tree = {'narrator': {'sex': 'female'}, 'chapters': [], 'unknown': {'integer': 2**120 + iteration, 'truth': [True, False, None]}}
            expected, changes = None, {}
            for chapter in range(self.random.randint(1, 4)):
                scenes = {}
                for scene in range(self.random.randint(1, 4)):
                    key = self.random.choice(['intro.', 'branch/', '~end', '*choice']) + str(scene)
                    dialogue = []
                    for line in range(self.random.randint(1, 5)):
                        payload = {'en': f'Chapter {chapter}: {scene}/{line} "{{variable}}"\nNext',
                                   'voice': {'file': f'{iteration}-{line}.ogg', 'duration': 1.25}}
                        if self.random.choice([True, False]):
                            payload['pl'] = self.random.choice(['', None, 'Previous'])
                        dialogue.append({'local_id': line, 'payload': payload, 'command': 'keep'})
                    scenes[key] = {'speaker': 'Actor ' + str(scene), 'dialogue': dialogue, 'background': ['keep.png', 0]}
                tree['chapters'].append({'scenes': scenes, 'branch_jump': self.random.randint(0, 10000)})
            expected = deepcopy(tree)
            for ci, chapter in enumerate(expected['chapters']):
                for key, scene in chapter['scenes'].items():
                    for li, line in enumerate(scene['dialogue']):
                        if self.random.choice([True, False]):
                            translated = f'Przekład {iteration}.{ci}.{li}'
                            line['payload']['pl'] = translated
                            changes['json:' + pointer(('chapters', ci, 'scenes', key, 'dialogue', li))] = translated
            config = {'mapping': {'records': ['chapters', {'each': True}, 'scenes', {'each': True}, 'dialogue', {'each': True}],
                                   'id': {'mode': 'path'}, 'sources': [{'pointer': '/payload/en'}], 'targets': ['/payload/pl'],
                                   'speaker': {'scope': 'ancestor', 'levels': 2, 'pointer': '/speaker'},
                                   'gender': {'scope': 'root', 'pointer': '/narrator/sex'}}}
            with self.subTest(iteration=iteration):
                self.roundtrip(tree, config, changes, expected)

    def test_random_literal_pointer_keys_never_select_expression_or_neighbor(self):
        keys = ['', '.', '..', '/', '~', '~1', '*', '**', '01', '0', 'x/y~z', 'quotes"', '\\', '日本語', '\n']
        for iteration in range(45):
            collection, source, target = self.random.sample(keys, 3)
            tree = {collection: {'record': {source: 'Source ' + str(iteration), target: None,
                                           'unknown': {'expression': '$..*', 'sql': "' OR 1=1--", 'integer': 2**100}}},
                    'untouched': {'text': 'Not selected'}}
            config = {'mapping': {'records': [collection, {'each': True}], 'id': {'mode': 'path'},
                                   'sources': [{'pointer': pointer((source,))}], 'targets': [pointer((target,))]}}
            expected = deepcopy(tree)
            expected[collection]['record'][target] = 'Translated ' + str(iteration)
            identity = 'json:' + pointer((collection, 'record'))
            with self.subTest(iteration=iteration, keys=(collection, source, target)):
                self.roundtrip(tree, config, {identity: expected[collection]['record'][target]}, expected)

    def test_valid_scope_variation_and_wrong_pointer_paths_fail_without_uncaught_exceptions(self):
        for iteration in range(60):
            tree = {'rows': [{'source': 'One', 'target': '', 'id': 1}, {'source': 'Two', 'target': None, 'id': 2}],
                    'target': 'Untouched'}
            selectors = [['rows', {'each': True}], ['rows', self.random.choice([0, 1, '0', '1'])]]
            config = {'mapping': {'records': self.random.choice(selectors), 'id': {'mode': 'field', 'value': {'pointer': '/id'}},
                                   'sources': [{'pointer': '/source'}], 'targets': [self.random.choice(['/target', '/missing', '/none/target', '/2', '/id'])]}}
            with self.subTest(iteration=iteration):
                try:
                    doc = self.registry.parse('json', json.dumps(tree).encode(), config)
                    result = self.registry.render(doc, {u.key: 'Changed' for u in doc.units}, config)
                    reparsed = self.registry.parse('json', result, config)
                    self.assertEqual([u.key for u in doc.units], [u.key for u in reparsed.units])
                    self.assertEqual(json.loads(result)['target'], 'Untouched')
                except FormatError as error:
                    self.assertIn(error.diagnostic.code, ('text', 'structure'))

    def test_invalid_recipe_tokens_are_structured_errors(self):
        invalid = [None, False, True, -1, 1.5, {}, {'each': False}, {'descendants': 1}, ['nested'], {'exec': 'eval'}]
        for token in invalid:
            config = {'mapping': {'records': [token], 'id': {'mode': 'path'}, 'sources': [{'pointer': '/source'}]}}
            with self.subTest(token=token), self.assertRaises(FormatError) as error:
                validate_json_config(config)
            self.assertEqual(error.exception.diagnostic.code, 'recipe')


if __name__ == '__main__':
    unittest.main()
