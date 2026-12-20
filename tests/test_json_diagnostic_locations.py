"""Exact JSON diagnostics and write snapshots with eager/lazy error locations."""
from contextlib import contextmanager
import json
import unittest
from unittest.mock import patch

from scriptneko.formats import contracts, json_format, json_mapping
from scriptneko.formats.builtins import default_registry
from scriptneko.formats.contracts import FormatError


def eager(location):
    return json_mapping.pointer(location) if isinstance(location, tuple) else location


# Frozen validation behavior from before lazy locations. Parser-seam adapters
# restore its eager pointer arguments, independently checking the new helpers.
def old_text(value, location, *, optional=False):
    if optional and (value is json_mapping.MISSING or value is None):
        return None
    if not isinstance(value, str):
        json_mapping.failure('JSON dialogue text must be a string or null', location, 'text')
    try:
        value.encode('utf-8')
    except UnicodeError as error:
        raise FormatError('text', 'JSON text must contain valid Unicode', location) from error
    return value


def old_metadata(value, location, *, preserve_empty=False):
    if value is json_mapping.MISSING or value is None or (value == '' and not preserve_empty):
        return None
    if type(value) not in (str, int, float, bool):
        json_mapping.failure('JSON character metadata must be scalar text, number or boolean', location, 'structure')
    result = str(value)
    old_text(result, location)
    return result


def old_scalar(value, location):
    if value is json_mapping.MISSING or value is None or value == '':
        return None
    if type(value) not in (str, int):
        json_mapping.failure('JSON ID must be a string or integer; booleans and containers are invalid', location, 'key')
    return str(value)


def old_record(data, record, specification):
    mode = specification['mode']
    if mode == 'path':
        return 'json:' + json_mapping.pointer(record), None
    if mode == 'key':
        if not record:
            json_mapping.failure('Root scalar has no key; choose path or field ID', '', 'key')
        return old_scalar(record[-1], json_mapping.pointer(record)), None
    value, path = json_mapping.resolve_ref(data, record, specification['value'])
    return old_scalar(value, json_mapping.pointer(path or record)), path


@contextmanager
def old_locations():
    with patch.object(json_format, 'text_value', lambda value, location, **options: old_text(value, eager(location), **options)), \
            patch.object(json_format, 'metadata_value', lambda value, location, **options: old_metadata(value, eager(location), **options)), \
            patch.object(json_format, 'scalar_id', lambda value, location: old_scalar(value, eager(location))), \
            patch.object(json_format, 'record_id', old_record):
        yield


def settings():
    return dict(mapping=dict(records=['chapters', 'chapter/one', 'rows', {'each': True}],
        id=dict(mode='field', value=dict(pointer='/id')), sources=[dict(pointer='/text')], targets=['/target~1name'],
        speaker=dict(scope='ancestor', levels=2, pointer='/actor/name'),
        gender=dict(scope='root', pointer='/meta/gender'),
        characters=dict(records=['cast', {'each': True}], id=dict(mode='field', value=dict(pointer='/id')),
                        link=dict(pointer='/actor_id'), name=dict(pointer='/name'), gender=dict(pointer='/gender'))))


def fixture():
    return dict(meta=dict(gender='F'), cast=[dict(id='actor', name='Catalog name', gender='F')],
        chapters={'chapter/one': dict(actor=dict(name='Ancestor name'),
            rows=[dict(id='line', text='Source {name}\n猫', **{'target/name': ''}, actor_id='actor')])})


class JsonDiagnosticLocationTests(unittest.TestCase):
    def parse_result(self, data, config, *, legacy=False):
        raw = json.dumps(data, ensure_ascii=True).encode()
        registry = default_registry()
        try:
            if legacy:
                with old_locations():
                    document = registry.parse('json', raw, config)
            else:
                document = registry.parse('json', raw, config)
            changes = {unit.key: 'Przekład {name}\n猫' for unit in document.units}
            rendered = registry.render(document, changes, config)
            references = {key: (value.record, value.source, value.destination, value.target_field)
                          for key, value in document.state.references.items()}
            return ('ok', document.units, document.diagnostics, references, rendered)
        except FormatError as error:
            return ('error', error.diagnostic.code, error.diagnostic.message, error.diagnostic.location,
                    type(error.__cause__).__name__ if error.__cause__ is not None else None)

    def compare(self, data, config):
        current = self.parse_result(data, config)
        self.assertEqual(current, self.parse_result(data, config, legacy=True))
        return current

    def test_record_root_ancestor_and_character_fields_preserve_full_write_snapshot(self):
        result = self.compare(fixture(), settings())
        self.assertEqual(result[0], 'ok')
        self.assertEqual(result[1][0].speaker, 'Ancestor name')
        self.assertEqual(result[3]['line'][3], '/chapters/chapter~1one/rows/0/target~1name')
        expected = fixture()
        expected['chapters']['chapter/one']['rows'][0]['target/name'] = 'Przekład {name}\n猫'
        self.assertEqual(json.loads(result[4]), expected)

    def test_exact_invalid_paths_and_unicode_exception_causes_are_preserved(self):
        row = ('chapters', 'chapter/one', 'rows', 0)
        cases = [(row + ('id',), False, 'key', '/chapters/chapter~1one/rows/0/id'),
                 (row + ('id',), '\ud800', 'text', '/chapters/chapter~1one/rows/0'),
                 (row + ('text',), '\ud800', 'text', '/chapters/chapter~1one/rows/0/text'),
                 (row + ('target/name',), '\ud800', 'text', '/chapters/chapter~1one/rows/0/target~1name'),
                 (row + ('actor_id',), False, 'key', '/chapters/chapter~1one/rows/0/actor_id'),
                 (('chapters', 'chapter/one', 'actor', 'name'), [], 'structure', '/chapters/chapter~1one/actor/name'),
                 (('chapters', 'chapter/one', 'actor', 'name'), '\ud800', 'text', '/chapters/chapter~1one/actor/name'),
                 (('meta', 'gender'), {}, 'structure', '/meta/gender'),
                 (('cast', 0, 'id'), False, 'key', '/cast/0/id'),
                 (('cast', 0, 'name'), [], 'structure', '/cast/0/name'),
                 (('cast', 0, 'name'), '\ud800', 'text', '/cast/0/name')]
        for path, value, code, location in cases:
            data = fixture()
            parent = data
            for part in path[:-1]:
                parent = parent[part]
            parent[path[-1]] = value
            with self.subTest(path=path, value=repr(value)):
                result = self.compare(data, settings())
                self.assertEqual((result[0], result[1], result[3]), ('error', code, location))
                if value == '\ud800':
                    self.assertEqual(result[4], 'UnicodeEncodeError')

    def test_root_record_and_path_or_key_ids_keep_required_pointer_strings(self):
        cases = [({'id': 'root', 'text': 'Source'}, dict(records=[], id=dict(mode='field', value=dict(pointer='/id')), sources=[dict(pointer='/text')], targets=['/target'])),
                 ('Root source', dict(records=[], id=dict(mode='path'), sources=[dict(pointer='')])),
                 ({'lines': ['Source']}, dict(records=['lines', {'each': True}], id=dict(mode='path'), sources=[dict(pointer='')])),
                 ({'lines': {'key/one': 'Source'}}, dict(records=['lines', {'each': True}], id=dict(mode='key'), sources=[dict(pointer='')]))]
        for data, mapping in cases:
            with self.subTest(data=data):
                self.assertEqual(self.compare(data, dict(mapping=mapping))[0], 'ok')
        config = dict(mapping=dict(records=[], id=dict(mode='field', value=dict(pointer='/id')), sources=[dict(pointer='/text')]))
        self.assertEqual(self.compare(dict(id='\ud800', text='Source'), config)[3], '')

    def test_unit_lengths_and_character_metadata_type_rules_remain_canonical(self):
        config = dict(mapping=dict(records=[{'each': True}], id=dict(mode='path'), sources=[dict(pointer='/text')],
            targets=['/target'], speaker=dict(pointer='/speaker')))
        for field in ('text', 'target'):
            data = [dict(text='ok', target='', speaker='Metadata name')]
            data[0][field] = 'large'
            with patch.object(contracts, 'MAX_UNIT_CHARACTERS', 4), self.subTest(field=field):
                result = self.compare(data, config)
                self.assertEqual((result[0], result[1], result[3]), ('error', 'limit', 'json:/0'))
        # Speaker length is not a unit text limit; preserve the existing policy.
        with patch.object(contracts, 'MAX_UNIT_CHARACTERS', 4):
            self.assertEqual(self.compare([dict(text='ok', target='', speaker='Metadata name')], config)[0], 'ok')


if __name__ == '__main__':
    unittest.main()
