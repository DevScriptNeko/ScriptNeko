"""Synthetic JSON mapping, writeback and safety boundaries; no external I/O."""

import codecs
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scriptneko.formats.builtins import default_registry
from scriptneko.formats.contracts import FormatError
from scriptneko.formats.json_mapping import upgrade_flat_json_config, validate_json_config
from scriptneko.formats.preview import preview_units
from scriptneko.adapters.format_files import GenericFileTemplate


def ref(value='', **options):
    return dict(pointer=value, **options)


def config(*, records=None, sources=None, **mapping):
    return {'mapping': {'records': [{'each': True}] if records is None else records,
                        'id': {'mode': 'path'},
                        'sources': [ref('/text')] if sources is None else sources,
                        **mapping}}


class JsonTreeMappingTests(unittest.TestCase):
    def setUp(self):
        self.registry = default_registry()

    def parse(self, value, settings):
        raw = json.dumps(value, ensure_ascii=False).encode()
        return self.registry.parse('json', raw, settings)

    def rendered(self, document, changes, settings):
        return json.loads(self.registry.render(document, changes, settings))

    def assert_code(self, code, operation):
        with self.assertRaises(FormatError) as error:
            operation()
        self.assertEqual(error.exception.diagnostic.code, code)

    def test_scalar_root_empty_map_key_and_string_list_write_exact_leaf(self):
        cases = [('Hello', config(records=[], sources=[ref('')]), 'json:', 'New'),
                 ({'': 'Hello', '*': 'World'}, config(sources=[ref('')]), 'json:/', {'': 'New', '*': 'World'}),
                 (['Hello', 'World'], config(sources=[ref('')]), 'json:/0', ['New', 'World'])]
        for data, settings, key, expected in cases:
            with self.subTest(data=data):
                doc = self.parse(data, settings)
                self.assertEqual(self.rendered(doc, {key: 'New'}, settings), expected)
                self.assertEqual(self.registry.render(doc, {}, settings), doc.raw)

    def test_nested_chapter_branch_selection_and_path_ids(self):
        data = {'chapters': [{'lines': [{'id': 1, 'text': 'First'}]}, {'lines': [{'id': 1, 'text': 'Second'}]}],
                'other': {'text': 'Not a dialogue'}}
        settings = config(records=['chapters', {'each': True}, 'lines', {'each': True}])
        doc = self.parse(data, settings)
        self.assertEqual([(u.key, u.source) for u in doc.units], [('json:/chapters/0/lines/0', 'First'), ('json:/chapters/1/lines/0', 'Second')])
        expected = deepcopy(data)
        expected['chapters'][1]['lines'][0]['text'] = 'New'
        self.assertEqual(self.rendered(doc, {doc.units[1].key: 'New'}, settings), expected)
        self.assert_code('duplicate_key', lambda: self.parse(data, config(records=settings['mapping']['records'], id={'mode': 'field', 'value': ref('/id')})))

    def test_literal_dots_slashes_tildes_stars_and_array_indices(self):
        data = {'rows.v1': {'*': [{'a/b~': 'Hello', 'translated': ''}]}}
        settings = config(records=['rows.v1', '*', '0'], sources=[ref('/a~1b~0')], targets=['/translated'])
        doc = self.parse(data, settings)
        self.assertEqual(doc.units[0].source, 'Hello')
        self.assertEqual(doc.units[0].key, 'json:/rows.v1/*/0')
        preview = preview_units(self.registry, doc, settings)[0]
        self.assertEqual((preview['target_field'], preview['record_pointer']), ('/rows.v1/*/0/translated', '/rows.v1/*/0'))
        self.assertEqual(self.rendered(doc, {doc.units[0].key: 'New'}, settings)['rows.v1']['*'][0]['a/b~'], 'Hello')
        self.assertFalse(self.parse(data, config(records=['rows.v1', '*', '00'], sources=[ref('/a~1b~0')])).units)

    def test_tuple_records_and_integer_selector_only_addresses_arrays(self):
        data = {'lines': [['Alice', 'F', 'Hello', ''], ['Bob', 'M', 'Bye', None]], '0': {'text': 'Keep'}}
        settings = config(records=['lines', {'each': True}], sources=[ref('/2')], targets=['/3'], speaker=ref('/0'), gender=ref('/1'))
        doc = self.parse(data, settings)
        self.assertEqual([(u.speaker, u.gender, u.target) for u in doc.units], [('Alice', 'F', ''), ('Bob', 'M', None)])
        self.assertEqual(self.rendered(doc, {doc.units[1].key: 'New'}, settings)['lines'][1], ['Bob', 'M', 'Bye', 'New'])
        self.assertFalse(self.parse(data, config(records=[0], sources=[ref('/text')])).units)

    def test_source_fallback_tracks_actual_selected_leaf_and_empty_text(self):
        settings = config(sources=[ref('/source'), ref('/fallback')])
        data = [{'source': '', 'fallback': 'Fallback'}, {'source': None, 'fallback': ''}, {'id': 'ignored'}]
        doc = self.parse(data, settings)
        self.assertEqual([u.source for u in doc.units], ['Fallback', ''])
        self.assertEqual([u['target_field'] for u in preview_units(self.registry, doc, settings)], ['/0/fallback', '/1/fallback'])
        self.assertEqual(self.rendered(doc, {doc.units[0].key: 'New'}, settings)[0], {'source': '', 'fallback': 'New'})
        self.assertEqual(doc.diagnostics[0].code, 'json_skipped')

    def test_explicit_overwrite_mode_is_writeback_without_saved_translation_evidence(self):
        data = [{'id': 'one', 'source': 'Original', 'fallback': 'Other'},
                {'id': 'two', 'source': '', 'fallback': 'Fallback'},
                {'id': 'three', 'source': None, 'fallback': 'Third'}]
        settings = config(id={'mode': 'field', 'value': ref('/id')},
                          sources=[ref('/source'), ref('/fallback')], targets=['/source'], target_mode='overwrite')
        document = self.parse(data, settings)
        self.assertEqual([(unit.source, unit.target) for unit in document.units],
                         [('Original', None), ('Fallback', None), ('Third', None)])
        self.assertEqual(sum(bool(unit.target and unit.target.strip()) for unit in document.units), 0)
        self.assertEqual(self.registry.get('json').preview_targets(document), ['/0/source', '/1/source', '/2/source'])
        self.assertTrue(all(unit['target'] is None for unit in preview_units(self.registry, document, settings)))
        expected = deepcopy(data)
        expected[1]['source'] = 'New translation'
        output = self.rendered(document, {'two': 'New translation'}, settings)
        self.assertEqual(output, expected)
        reparsed = self.parse(output, settings)
        self.assertEqual([(unit.source, unit.target) for unit in reparsed.units],
                         [('Original', None), ('New translation', None), ('Third', None)])

    def test_flat_without_target_migrates_to_overwrite_and_keeps_original_progress_zero(self):
        old = {'id_field': 'id', 'text_field': 'text', 'fallback_text_fields': ['fallback']}
        settings = upgrade_flat_json_config(old)
        self.assertEqual(settings['mapping']['target_mode'], 'overwrite')
        self.assertEqual(settings['mapping']['targets'], ['/text'])
        document = self.parse([{'id': 'one', 'text': 'Hello'},
                               {'id': 'two', 'text': '', 'fallback': 'Fallback'},
                               {'id': 'three', 'fallback': 'Create the primary field'}], settings)
        self.assertTrue(all(unit.target is None for unit in document.units))
        self.assertEqual(self.registry.get('json').preview_targets(document), ['/0/text', '/1/text', '/2/text'])
        self.assertEqual(self.rendered(document, {'two': 'Nowe', 'three': 'Primary'}, settings),
                         [{'id': 'one', 'text': 'Hello'}, {'id': 'two', 'text': 'Nowe', 'fallback': 'Fallback'},
                          {'id': 'three', 'fallback': 'Create the primary field', 'text': 'Primary'}])

    def test_separate_translation_mode_remains_distinct_from_explicit_overwrite(self):
        data = [{'text': 'Source', 'target': 'Already translated'}]
        separate = config(targets=['/target'], target_mode='separate')
        implicit_separate = config(targets=['/target'])
        overwrite = config(targets=['/target'], target_mode='overwrite')
        self.assertEqual(self.parse(data, separate).units[0].target, 'Already translated')
        self.assertEqual(self.parse(data, implicit_separate).units[0].target, 'Already translated')
        self.assertIsNone(self.parse(data, overwrite).units[0].target)
        migrated = upgrade_flat_json_config({'id_field': 'id', 'text_field': 'source', 'target_text_fields': ['target']})
        self.assertNotIn('target_mode', migrated['mapping'])
        self.assertEqual(self.parse([{'id': 'one', 'source': 'Source', 'target': 'Saved'}], migrated).units[0].target, 'Saved')
        self.assert_code('recipe', lambda: validate_json_config(config(target_mode='legacy')))
        self.assert_code('recipe', lambda: validate_json_config(config(target_mode='separate')))
        self.assert_code('recipe', lambda: validate_json_config(config(target_mode='separate', targets=[])))
        implicit_write = self.parse(data, config(target_mode='overwrite'))
        self.assertIsNone(implicit_write.units[0].target)
        self.assertEqual(self.registry.get('json').preview_targets(implicit_write), ['/0/text'])

    def test_heterogeneous_string_object_and_tuple_records_share_typed_alternatives(self):
        data = ['Scalar source', {'text': 'Object source', 'translation': None, 'keep': {'text': 'Metadata'}},
                ['Alice', 'F', 'Tuple source', '', {'unknown': 1}],
                {'text': 'Missing target leaf', 'unknown': [1, 2]},
                {'text': '', 'translation': '', 'unknown': 'empty source is valid'}]
        settings = config(sources=[ref('/text'), ref('/2'), ref('')], targets=['/translation', '/3', ''])
        document = self.parse(data, settings)
        self.assertEqual([unit.source for unit in document.units],
                         ['Scalar source', 'Object source', 'Tuple source', 'Missing target leaf', ''])
        self.assertEqual(self.registry.get('json').preview_targets(document),
                         ['/0', '/1/translation', '/2/3', '/3/translation', '/4/translation'])
        changes = {unit.key: f'Translated {index}' for index, unit in enumerate(document.units)}
        expected = deepcopy(data)
        expected[0] = 'Translated 0'
        expected[1]['translation'] = 'Translated 1'
        expected[2][3] = 'Translated 2'
        expected[3]['translation'] = 'Translated 3'
        expected[4]['translation'] = 'Translated 4'
        self.assertEqual(self.rendered(document, changes, settings), expected)

    def test_unused_wrong_type_source_alternatives_never_coerce_or_replace_containers(self):
        data = [{'source': {'keep': [1, 2]}, 'fallback': 'Actual source'},
                {'source': 'First source', 'fallback': ['Keep']},
                {'source': False, 'fallback': ''}]
        settings = config(sources=[ref('/source'), ref('/fallback')])
        document = self.parse(data, settings)
        self.assertEqual([unit.source for unit in document.units], ['Actual source', 'First source', ''])
        self.assertEqual(self.registry.get('json').preview_targets(document), ['/0/fallback', '/1/source', '/2/fallback'])
        expected = deepcopy(data)
        expected[0]['fallback'] = 'New'
        self.assertEqual(self.rendered(document, {document.units[0].key: 'New'}, settings), expected)
        self.assert_code('text', lambda: self.parse([{'source': {'keep': 1}, 'fallback': False}], settings))

    def test_unused_wrong_type_target_alternatives_leave_containers_unchanged(self):
        data = [{'text': 'Source', 'target': {'keep': [1, 2]}, 'safe': ''},
                {'text': 'Other', 'target': False, 'safe': 'Previous'},
                {'text': 'Third', 'target': {'nested': 'Keep'}}]
        settings = config(targets=['/target', '/safe', ''])
        document = self.parse(data, settings)
        self.assertEqual([unit.target for unit in document.units], ['', 'Previous', None])
        self.assertEqual(self.registry.get('json').preview_targets(document), ['/0/safe', '/1/safe', '/2/safe'])
        expected = deepcopy(data)
        for index in range(len(expected)):
            expected[index]['safe'] = f'New {index}'
        self.assertEqual(self.rendered(document, {unit.key: f'New {index}' for index, unit in enumerate(document.units)}, settings), expected)
        self.assert_code('text', lambda: self.parse([{'text': 'Source', 'target': {'keep': True}}], config(targets=['/target', ''])))

    def test_target_priority_preserves_null_empty_and_only_adds_existing_parent_leaf(self):
        data = [{'text': 'One', 'target': '', 'legacy': 'Previous'},
                {'text': 'Two', 'target': None, 'legacy': ''},
                {'text': 'Three', 'locales': {'en': 'Keep'}}]
        settings = config(targets=['/target', '/legacy', '/locales/pl'])
        doc = self.parse(data, settings)
        self.assertEqual([u.target for u in doc.units], ['Previous', None, None])
        self.assertEqual(self.registry.get('json').preview_targets(doc), ['/0/legacy', '/1/target', '/2/target'])
        result = self.rendered(doc, {doc.units[2].key: 'New'}, settings)
        self.assertEqual(result[2], {'text': 'Three', 'locales': {'en': 'Keep'}, 'target': 'New'})
        nested = config(targets=['/locales/pl'])
        self.assertEqual(self.rendered(self.parse([data[2]], nested), {'json:/0': 'Nowe'}, nested)[0]['locales'], {'en': 'Keep', 'pl': 'Nowe'})
        self.assert_code('structure', lambda: self.parse([{'text': 'No parent'}], nested))
        self.assert_code('structure', lambda: self.parse([['Hello']], config(sources=[ref('/0')], targets=['/1'])))

    def test_root_and_exact_ancestor_metadata(self):
        data = {'sex': 'female', 'groups': [{'speaker': 'Alice', 'lines': [{'text': 'Hello'}, {'text': 'Bye'}]}]}
        settings = config(records=['groups', {'each': True}, 'lines', {'each': True}],
                          speaker=ref('/speaker', scope='ancestor', levels=2), gender=ref('/sex', scope='root'))
        doc = self.parse(data, settings)
        self.assertEqual([(u.speaker, u.gender) for u in doc.units], [('Alice', 'F'), ('Alice', 'F')])
        settings['mapping']['speaker']['levels'] = 1
        self.assertIsNone(self.parse(data, settings).units[0].speaker)

    def test_root_source_concrete_leaf_and_duplicate_write_destination(self):
        data = {'source': 'Hello', 'rows': [{'id': 1}]}
        settings = config(records=['rows', {'each': True}], sources=[ref('/source', scope='root')])
        doc = self.parse(data, settings)
        self.assertEqual(preview_units(self.registry, doc, settings)[0]['target_field'], '/source')
        self.assertEqual(self.rendered(doc, {'json:/rows/0': 'New'}, settings), {'source': 'New', 'rows': [{'id': 1}]})
        data['rows'].append({'id': 2})
        self.assert_code('structure', lambda: self.parse(data, settings))

    def test_catalog_dictionary_lookup_direct_metadata_precedence_and_unknown_link(self):
        data = {'characters': {'a': {'name': 'Alice', 'sex': 'female'}, 'b': {'name': 'Bob', 'sex': 'male'}},
                'lines': [{'text': 'Hello', 'actor': 'a'}, {'text': 'Bye', 'actor': 'b', 'name': 'Direct', 'sex': 'F'}, {'text': '?', 'actor': 'missing'}]}
        settings = config(records=['lines', {'each': True}], speaker=ref('/name'), gender=ref('/sex'),
                          characters={'records': ['characters', {'each': True}], 'id': {'mode': 'key'},
                                      'link': ref('/actor'), 'name': ref('/name'), 'gender': ref('/sex')})
        doc = self.parse(data, settings)
        self.assertEqual([(u.speaker, u.gender) for u in doc.units], [('Alice', 'F'), ('Direct', 'F'), (None, 'unknown')])
        self.assertEqual(doc.diagnostics[-1].code, 'json_character_missing')

    def test_catalog_list_lookup_and_duplicate_catalog_ids(self):
        data = {'characters': [{'id': 0, 'name': 'Zero', 'sex': 2}], 'lines': [{'text': 'Hello', 'actor': 0}]}
        settings = config(records=['lines', {'each': True}], characters={
            'records': ['characters', {'each': True}], 'id': {'mode': 'field', 'value': ref('/id')},
            'link': ref('/actor'), 'name': ref('/name'), 'gender': ref('/sex')}) | {'gender_map': {'2': 'F'}}
        self.assertEqual((self.parse(data, settings).units[0].speaker, self.parse(data, settings).units[0].gender), ('Zero', 'F'))
        data['characters'].append({'id': '0', 'name': 'Duplicate'})
        self.assert_code('duplicate_key', lambda: self.parse(data, settings))

    def test_explicit_empty_speaker_is_narrator_and_never_replaced_by_character_lookup(self):
        data = {'characters': {'actor': {'name': 'Alice', 'sex': 'F'}, 'narrator': {'name': '', 'sex': ''}},
                'lines': [{'text': 'Narration', 'name': '', 'actor': 'actor'},
                          {'text': 'Undeclared speaker', 'actor': 'actor'},
                          {'text': 'Null speaker', 'name': None, 'actor': 'actor'},
                          {'text': 'Catalog narrator', 'actor': 'narrator'},
                          {'text': 'Unknown', 'name': None}]}
        settings = config(records=['lines', {'each': True}], speaker=ref('/name'), gender=ref('/sex'),
                          characters={'records': ['characters', {'each': True}], 'id': {'mode': 'key'},
                                      'link': ref('/actor'), 'name': ref('/name'), 'gender': ref('/sex')})
        document = self.parse(data, settings)
        self.assertEqual([unit.speaker for unit in document.units], ['', 'Alice', 'Alice', '', None])
        self.assertEqual([unit.gender for unit in document.units], ['F', 'F', 'F', 'unknown', 'unknown'])
        direct = config(speaker=ref('/name'))
        self.assertEqual([unit.speaker for unit in self.parse([{'text': 'Narrator', 'name': ''},
                                                            {'text': 'Missing'}, {'text': 'Null', 'name': None}], direct).units], ['', None, None])

    def test_descendant_search_filters_only_known_dialogue_nodes(self):
        data = {'blocks': [{'type': 'dialogue', 'text': 'One', 'nested': {'type': 'dialogue', 'text': 'Two'}}, {'type': 'sound', 'text': 'Skip'}]}
        settings = config(records=[{'descendants': True}], filters=[{'value': ref('/type'), 'equals': 'dialogue'}])
        self.assertEqual([u.source for u in self.parse(data, settings).units], ['One', 'Two'])
        self.assert_code('structure', lambda: self.parse(data, config(records=[{'descendants': True}, {'descendants': True}])))

    def test_required_nonnull_and_filter_boolean_numeric_separation(self):
        data = [{'text': str(value), 'ready': value} for value in (False, 0, '', None)]
        settings = config(required=[ref('/ready')])
        self.assertEqual(len(self.parse(data, settings).units), 3)
        settings['mapping']['filters'] = [{'value': ref('/ready'), 'equals': False}]
        self.assertEqual([u.source for u in self.parse(data, settings).units], ['False'])
        settings['mapping']['required'] = []
        settings['mapping']['filters'][0]['equals'] = None
        self.assertEqual([u.source for u in self.parse(data, settings).units], ['None'])

    def test_field_ids_zero_missing_null_empty_and_wrong_types(self):
        settings = config(id={'mode': 'field', 'value': ref('/id')})
        self.assertEqual([u.key for u in self.parse([{'id': 0, 'text': 'Zero'}, {'id': None, 'text': 'Skip'}, {'id': '', 'text': 'Skip'}, {'text': 'Skip'}], settings).units], ['0'])
        for value in (False, True, {}, [], 1.2):
            self.assert_code('key', lambda value=value: self.parse([{'id': value, 'text': 'Wrong'}], settings))

    def test_filter_numeric_comparison_uses_json_number_type_but_keeps_booleans_separate(self):
        settings = config(filters=[{'value': ref('/code'), 'equals': 1}])
        data = [{'text': 'Integer', 'code': 1}, {'text': 'Decimal', 'code': 1.0},
                {'text': 'Boolean', 'code': True}, {'text': 'String', 'code': '1'}]
        self.assertEqual([u.source for u in self.parse(data, settings).units], ['Integer', 'Decimal'])

    def test_wrong_source_target_metadata_types_are_actionable(self):
        for value in (False, 0, {}, []):
            self.assert_code('text', lambda value=value: self.parse([{'text': value}], config()))
            self.assert_code('text', lambda value=value: self.parse([{'text': 'Source', 'target': value}], config(targets=['/target'])))
        self.assert_code('structure', lambda: self.parse([{'text': 'Source', 'speaker': {'name': 'Wrong'}}], config(speaker=ref('/speaker'))))

    def test_targets_cannot_overwrite_identity_character_metadata_or_catalog(self):
        for field, mapping in [('id', {'id': {'mode': 'field', 'value': ref('/id')}}), ('name', {'speaker': ref('/name')}), ('sex', {'gender': ref('/sex')})]:
            self.assert_code('structure', lambda field=field, mapping=mapping: self.parse([{'id': 'one', 'text': 'Source', 'name': 'Alice', 'sex': 'F'}], config(targets=['/' + field], **mapping)))

    def test_recipe_validation_rejects_executable_aliases_and_malformed_options(self):
        bad = [config(records=['$.lines[*]'], sources=[]), config(records=[True]), config(records=[{'each': 1}]),
               config(records=[{'eval': 'code'}]), config(sources=[ref('not/a/pointer')]), config(sources=[ref('/wrong~2')]),
               config(sources=[ref('/text', scope='root', levels=1)]), config(characters=None), config(targets=['/a', '/a']),
               config(filters=[{'value': ref('/text'), 'equals': {}}]), config(id={'mode': 'key', 'value': ref('/id')}),
               {'id_field': 'id', 'text_field': 'text'}, config() | {'other': True}]
        for settings in bad:
            with self.subTest(settings=settings):
                self.assert_code('recipe', lambda: validate_json_config(settings))

    def test_gender_casefold_map_conflicts_and_valid_normalization(self):
        settings = config(gender=ref('/gender')) | {'gender_map': {'FEMALE': 'f', 'female': 'F'}}
        normalized = validate_json_config(settings)
        self.assertEqual(normalized['gender_map'], {'female': 'F'})
        self.assertEqual(settings['gender_map'], {'FEMALE': 'f', 'female': 'F'})
        self.assertEqual(self.parse([{'text': 'Source', 'gender': ' Female '}], settings).units[0].gender, 'F')
        self.assert_code('recipe', lambda: validate_json_config(config() | {'gender_map': {'M': 'M', 'm': 'F'}}))

    def test_format_rejects_nonfinite_deep_large_and_duplicate_key_input(self):
        for raw in (b'{"rows":1e400}', b'{"rows":NaN}', b'{"a":1,"a":2}', b'{', b'{"rows":Infinity}'):
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                self.registry.parse('json', raw, config())
        self.assert_code('limit', lambda: self.registry.parse('json', ('[' * 129 + '0' + ']' * 129).encode(), config()))
        with patch('scriptneko.formats.json_mapping.MAX_JSON_NODES', 5):
            self.assert_code('limit', lambda: self.parse(['One', 'Two', 'Three', 'Four', 'Five'], config(sources=[ref('')])))
        with patch('scriptneko.formats.json_mapping.MAX_DOCUMENT_UNITS', 2):
            self.assert_code('limit', lambda: self.parse(['One', 'Two', 'Three'], config(sources=[ref('')])))
        with patch('scriptneko.formats.json_mapping.MAX_SELECTOR_VISITS', 2):
            self.assert_code('limit', lambda: self.parse(['One', 'Two', 'Three'], config(sources=[ref('')])))

    def test_string_braces_escaped_quotes_do_not_change_depth_and_surrogates_rejected(self):
        source = '[{' * 1000 + '\\"' + '}]' * 1000
        self.assertEqual(self.parse([{'text': source}], config()).units[0].source, source)
        self.assert_code('text', lambda: self.registry.parse('json', b'[{"text":"\\ud800"}]', config()))

    def test_bom_newline_encoding_unknown_fields_and_detached_preview(self):
        settings = config(records=['rows', {'each': True}], targets=['/target'], gender=ref('/sex'))
        data = '{\r\n  "metadata": {"keep": [1, true, null]},\r\n  "rows": [{"text":"Hello","target":"","sex":"F","keep":{"x":1}}]\r\n}\r\n'
        raw = codecs.BOM_UTF16_LE + data.encode('utf-16-le')
        doc = self.registry.parse('json', raw, settings)
        preview = preview_units(self.registry, doc, settings)
        self.assertEqual((preview[0]['gender'], preview[0]['target_field']), ('F', '/rows/0/target'))
        preview[0]['sample_json']['keep']['x'] = 2
        self.assertEqual(preview_units(self.registry, doc, settings)[0]['sample_json']['keep'], {'x': 1})
        rendered = self.registry.render(doc, {doc.units[0].key: 'Nowe'}, settings)
        self.assertTrue(rendered.startswith(codecs.BOM_UTF16_LE))
        text = rendered[len(codecs.BOM_UTF16_LE):].decode('utf-16-le')
        self.assertTrue(text.endswith('\r\n'))
        self.assertNotIn('\n', text.replace('\r\n', ''))
        expected = json.loads(data)
        expected['rows'][0]['target'] = 'Nowe'
        self.assertEqual(json.loads(text), expected)

    def test_frozen_destination_requires_same_mapping_before_render(self):
        settings = config(targets=['/target'])
        doc = self.parse([{'text': 'Source', 'target': ''}], settings)
        changed = deepcopy(settings)
        changed['mapping']['targets'] = ['/text']
        self.assert_code('structure', lambda: self.registry.render(doc, {doc.units[0].key: 'New'}, changed))

    def test_unicode_json_escapes_keep_unknown_metadata_and_legacy_codec_exportable(self):
        settings = config(records=['rows', {'each': True}], targets=['/target']) | {'encoding': 'ascii'}
        raw = b'{"metadata":"\\u65e5\\u672c\\u8a9e","opaque":"\\ud800","rows":[{"text":"Hello","target":""}]}'
        document = self.registry.parse('json', raw, settings)
        output = self.registry.render(document, {'json:/rows/0': 'Zażółć 猫'}, settings)
        values = json.loads(output.decode('ascii'))
        self.assertEqual(values['metadata'], '日本語')
        self.assertEqual(values['opaque'], '\ud800')
        self.assertEqual(values['rows'][0]['target'], 'Zażółć 猫')
        self.assertEqual(self.registry.parse('json', output, settings).units[0].target, 'Zażółć 猫')

    def test_writeback_keeps_numeric_literals_including_new_target_and_legacy_codec(self):
        from decimal import Decimal
        raw = (b'[{"text":"Hello","data":[9007199254740993.0,1e-325,-0,1.2300E+02,'
               b'{"value":0.1234567890123456789012345,"label":"1e-325"}]}]')
        for options in ({}, {'targets': ['/target']}):
            settings = config(**options) | {'encoding': 'ascii'}
            document = self.registry.parse('json', raw, settings)
            output = self.registry.render(document, {'json:/0': 'Hej 猫 1e-325'}, settings)
            decoded = json.loads(output, parse_float=Decimal)
            self.assertEqual(decoded[0]['data'], json.loads(raw, parse_float=Decimal)[0]['data'])
            self.assertIn(b'9007199254740993.0, 1e-325, -0, 1.2300E+02', output)
            self.assertEqual(decoded[0]['target' if options else 'text'], 'Hej 猫 1e-325')

    def test_streaming_export_never_joins_json_and_normalizes_excessive_indentation(self):
        settings = config(records=['rows', {'each': True}], targets=['/target'])
        for indentation in ('\t', ' ' * 8, ' ' * 4096):
            raw = ('{\n' + indentation + '"rows":[{"text":"Source","target":""}],"unknown":{"nested":[1,2,3]}\n}\n').encode()
            document = self.registry.parse('json', raw, settings)
            with self.subTest(indentation=len(indentation)), patch('scriptneko.formats.json_format.json.dumps', side_effect=AssertionError('No joined JSON serialization')):
                output = self.registry.render(document, {'json:/rows/0': 'New'}, settings)
            expected_indent = indentation if len(indentation) <= 8 else '  '
            self.assertTrue(output.decode().splitlines()[1].startswith(expected_indent + '"rows"'))
            self.assertEqual(json.loads(output)['rows'][0]['target'], 'New')
            self.assertEqual(json.loads(output)['unknown'], {'nested': [1, 2, 3]})
            self.assertEqual(document.raw, raw)

    def test_expanding_deep_unknown_metadata_rejects_before_output_file_replacement(self):
        settings = config(records=['rows', {'each': True}], targets=['/target'])
        unknown = {'keep': 'Value'}
        for _ in range(24):
            unknown = {'nested': unknown, 'wide': [1, 2, 3]}
        raw = ('{\n        "rows":[{"text":"Source","target":""}],"unknown":' + json.dumps(unknown, separators=(',', ':')) + '\n}\n').encode()
        document = self.registry.parse('json', raw, settings)
        definition = dict(schema_version=2, name='Streaming JSON test', template_type='json', file_extension='.json', config=settings)
        template = GenericFileTemplate(definition, registry=self.registry)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.json'
            exported = Path(directory) / 'export.json'
            source.write_bytes(raw)
            exported.write_bytes(b'Existing successful export')
            with patch('scriptneko.formats.json_format.MAX_DOCUMENT_BYTES', 1024):
                self.assert_code('limit', lambda: template.save_translations(source, {'json:/rows/0': 'New'}, exported))
                self.assert_code('limit', lambda: template.save_translations(source, {'json:/rows/0': 'New'}))
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(exported.read_bytes(), b'Existing successful export')
            self.assertEqual(document.state.data['rows'][0]['target'], '')

    def test_byte_budget_counts_utf16_bom_newline_and_final_encoder_bytes(self):
        settings = config(targets=['/target'])
        raw = codecs.BOM_UTF16_LE + '[{"text":"Hello","target":""}]\r\n'.encode('utf-16-le')
        document = self.registry.parse('json', raw, settings)
        output = self.registry.render(document, {'json:/0': '猫'}, settings)
        self.assertTrue(output.startswith(codecs.BOM_UTF16_LE))
        self.assertTrue(output.endswith('\r\n'.encode('utf-16-le')))
        with patch('scriptneko.formats.json_format.MAX_DOCUMENT_BYTES', len(output)):
            self.assertEqual(self.registry.render(document, {'json:/0': '猫'}, settings), output)
        with patch('scriptneko.formats.json_format.MAX_DOCUMENT_BYTES', len(output) - 1):
            self.assert_code('limit', lambda: self.registry.render(document, {'json:/0': '猫'}, settings))

    def test_stateful_encoding_keeps_streaming_chunk_boundaries_and_byte_limit_exact(self):
        settings = config(targets=['/target']) | {'encoding': 'iso2022_jp'}
        raw = json.dumps([{'text': '日本語', 'target': '', 'unknown': '保持'}], ensure_ascii=False).encode('iso2022_jp')
        document = self.registry.parse('json', raw, settings)
        target = '翻訳' * 10000 + '終'
        output = self.registry.render(document, {'json:/0': target}, settings)
        self.assertEqual(json.loads(output.decode('iso2022_jp')), [{'text': '日本語', 'target': target, 'unknown': '保持'}])
        with patch('scriptneko.formats.json_format.MAX_DOCUMENT_BYTES', len(output)):
            self.assertEqual(self.registry.render(document, {'json:/0': target}, settings), output)
        with patch('scriptneko.formats.json_format.MAX_DOCUMENT_BYTES', len(output) - 1):
            self.assert_code('limit', lambda: self.registry.render(document, {'json:/0': target}, settings))

    def test_unicode_escape_retry_respects_output_budget_instead_of_retaining_partial_output(self):
        settings = config(targets=['/target']) | {'encoding': 'ascii'}
        document = self.registry.parse('json', b'[{"text":"Hello","target":"","unknown":"Keep"}]', settings)
        target = '日本語' * 20
        output = self.registry.render(document, {'json:/0': target}, settings)
        with patch('scriptneko.formats.json_format.MAX_DOCUMENT_BYTES', len(output)):
            self.assertEqual(self.registry.render(document, {'json:/0': target}, settings), output)
        with patch('scriptneko.formats.json_format.MAX_DOCUMENT_BYTES', len(output) - 1):
            self.assert_code('limit', lambda: self.registry.render(document, {'json:/0': target}, settings))
        self.assertEqual(document.state.data[0]['target'], '')

    def test_label_and_binary_transform_codecs_are_rejected_before_json_decoding(self):
        for encoding in ('idna', 'punycode', 'zlib_codec', 'base64_codec', 'rot_13', 'not_a_real_codec'):
            with self.subTest(encoding=encoding):
                self.assert_code('encoding', lambda: validate_json_config(config() | {'encoding': encoding}))

    def test_explicit_flat_recipe_migration_escapes_literal_field_names(self):
        old = {'text_path': 'chapters.0.lines', 'id_field': '__key_id', 'text_field': 'source.text',
               'fallback_text_fields': ['fallback/text'], 'target_text_fields': ['target'], 'target_text_field': 'legacy',
               'speaker_field': 'speaker.name', 'gender_map': {'F': 'f'}, 'skip_existing_targets': True}
        new = upgrade_flat_json_config(old)
        self.assertEqual(new['mapping']['records'], ['chapters', '0', 'lines', {'each': True}])
        self.assertEqual(new['mapping']['sources'], [ref('/source.text'), ref('/fallback~1text')])
        self.assertEqual(new['mapping']['targets'], ['/target', '/legacy'])
        self.assertEqual(new['gender_map'], {'f': 'F'})
        self.assertTrue(new['skip_existing_targets'])
        self.assertNotIn('mapping', old)
        no_target = upgrade_flat_json_config({'id_field': 'id', 'text_field': 'source', 'fallback_text_fields': ['fallback']})
        self.assertEqual(no_target['mapping']['targets'], ['/source'])

    def test_migration_rejects_ambiguous_historical_numeric_collection_segments(self):
        for path in ('rows.01.lines', 'rows.00.lines', 'rows.٠١.lines', 'rows.².lines'):
            with self.subTest(path=path):
                self.assert_code('recipe', lambda: upgrade_flat_json_config({'id_field': 'id', 'text_field': 'text', 'text_path': path}))
        migrated = upgrade_flat_json_config({'id_field': 'id', 'text_field': 'text', 'text_path': 'rows.0.lines'})
        self.assertEqual(migrated['mapping']['records'], ['rows', '0', 'lines', {'each': True}])


if __name__ == '__main__':
    unittest.main()
