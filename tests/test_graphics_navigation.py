"""One filtered, scoped neighbor query also handles gallery page boundaries."""
import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
import test_project_graphics as graphics_fixture


class GraphicsNavigationTests(fixture.AppTestCase):
    setUp = graphics_fixture.GraphicsTests.setUp
    create = graphics_fixture.GraphicsTests.create
    assert_code = graphics_fixture.GraphicsTests.assert_code

    def test_collection_page_limit_can_reach_500_without_expanding_child_or_neighbor_queries(self):
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        identifier = self.create()['graphic']['id']
        base = f'/api/v1/projects/{self.project}/graphics'
        schemas = json.loads((Path(__file__).parents[1] / 'schemas/project-graphics.openapi.json').read_text(encoding='utf-8'))['components']['schemas']
        validate = Draft202012Validator({'$ref': '#/components/schemas/Page', 'components': {'schemas': schemas}})
        for limit in (192, 384, 500):
            with self.subTest(limit=limit):
                page = self.service.page(self.admin, self.project, {'limit': limit})
                self.assertEqual((page['limit'], page['total']), (limit, 1))
                response = self.client.get(base + f'?limit={limit}')
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json['limit'], limit)
                validate.validate(response.json)
        self.assert_code('invalid', lambda: self.service.page(self.admin, self.project, {'limit': 501}))
        self.assertEqual(self.client.get(base + '?limit=501').status_code, 400)
        for suffix, read in ((f'/{identifier}/versions', lambda limit: self.service.versions(self.admin, self.project, identifier, {'limit': limit})),
                             (f'/{identifier}/comments', lambda limit: self.service.comments(self.admin, self.project, identifier, {'limit': limit})),
                             (f'/{identifier}/activity', lambda limit: self.service.activity(self.admin, self.project, identifier, {'limit': limit})),
                             ('/tags', lambda limit: self.service.tags(self.admin, self.project, {'limit': limit}))):
            with self.subTest(suffix=suffix):
                self.assertEqual(read(100)['limit'], 100)
                self.assert_code('invalid', lambda: read(101))
                self.assertEqual(self.client.get(base + suffix + '?limit=101').status_code, 400)
        self.assertEqual(self.client.get(base + f'/{identifier}/neighbors?limit=500').status_code, 400)

    def test_neighbors_share_listing_filters_sort_and_cross_page_position(self):
        identifiers = [self.create(name=f'DEMO {number:02}.png')['graphic']['id'] for number in range(26)]
        tag = self.service.create_tag(self.admin, self.project, dict(operation_id=uuid4().hex, name='navigation', color='purple'))['tag']['id']
        for identifier in identifiers[:25]:
            self.service.assign_tags(self.admin, self.project, identifier, dict(operation_id=uuid4().hex, expected_revision=0, tag_ids=[tag]))
        query = dict(q='DEMO', sort='name', locale='pl', status='not_started', tag_id=tag)
        value = self.service.neighbors(self.admin, self.project, identifiers[23], query)
        self.assertEqual((value['position'], value['total'], value['previous_id'], value['next_id']), (24, 25, identifiers[22], identifiers[24]))
        first = self.service.neighbors(self.admin, self.project, identifiers[0], query)
        last = self.service.neighbors(self.admin, self.project, identifiers[24], query)
        outside = self.service.neighbors(self.admin, self.project, identifiers[25], query)
        self.assertIsNone(first['previous_id'])
        self.assertIsNone(last['next_id'])
        self.assertEqual(last['previous_id'], identifiers[23])
        self.assertEqual((outside['position'], outside['total'], outside['previous_id'], outside['next_id']), (None, 25, None, None))
        listed = self.service.page(self.admin, self.project, query | dict(limit=24, offset=24))
        self.assertEqual(listed['graphics'][0]['id'], value['next_id'])
        empty = self.service.neighbors(self.admin, self.project, identifiers[0], dict(q="' OR 1=1 --"))
        self.assertEqual((empty['position'], empty['total']), (None, 0))
        schemas = json.loads((Path(__file__).parents[1] / 'schemas/project-graphics.openapi.json').read_text(encoding='utf-8'))['components']['schemas']
        validator = Draft202012Validator({'$ref': '#/components/schemas/Neighbors', 'components': {'schemas': schemas}})
        for result in (value, first, last, outside, empty):
            validator.validate(result)

    def test_neighbors_recheck_membership_feature_scope_and_strict_query(self):
        identifier = self.create()['graphic']['id']
        self.assert_code('invalid', lambda: self.service.neighbors(self.admin, self.project, identifier, dict(limit=1)))
        self.assert_code('invalid', lambda: self.service.neighbors(self.admin, self.project, identifier, dict(sort='g.name;DROP TABLE projects')))
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assert_code('forbidden', lambda: self.service.neighbors(self.member, self.project, identifier))
        with self.service.work(write=True) as work:
            other = work.projects.create(dict(folder='NavigationOther', name='Other', templates=[]))
            work.projects.patch(other.id, {'allow_graphics': True})
            work.commit()
        self.assert_code('not_found', lambda: self.service.neighbors(self.admin, other.id, identifier))
        fixture.set_project_features('Fixture', allow_graphics=False)
        self.assert_code('disabled', lambda: self.service.neighbors(self.admin, self.project, identifier))

    def test_original_byte_size_sort_is_global_across_pages_and_neighbors_with_stable_ties(self):
        saved = [self.create(name=f'Size {number}.png', data=self.red + b'\0' * padding)
                 for number, padding in enumerate((300, 0, 100, 100, 200))]
        size_by_id = {item['graphic']['id']: item['version']['size'] for item in saved}
        smallest = saved[1]
        graphic = smallest['graphic']
        self.service.upload_version(self.admin, self.project, graphic['id'],
            dict(operation_id=uuid4().hex, expected_revision=graphic['revision'], kind='localized',
                 locale='pl', source_version_id=graphic['current_source_version_id']),
            BytesIO(self.blue + b'\0' * 5000), 'very-large-localization.png')
        for sort in ('size_asc', 'size_desc'):
            with self.subTest(sort=sort):
                sign = 1 if sort == 'size_asc' else -1
                expected = sorted(size_by_id, key=lambda identity: (sign * size_by_id[identity], identity))
                query = {'q': 'Size', 'sort': sort}
                pages = [self.service.page(self.admin, self.project, query | dict(limit=2, offset=offset))
                         for offset in range(0, 6, 2)]
                self.assertEqual([item['id'] for page in pages for item in page['graphics']], expected)
                self.assertTrue(all(page['total'] == 5 for page in pages))
                self.assertEqual([item['source']['size'] for page in pages for item in page['graphics']],
                                 [size_by_id[identity] for identity in expected])
                for position, identity in enumerate(expected):
                    neighbors = self.service.neighbors(self.admin, self.project, identity, query)
                    self.assertEqual((neighbors['position'], neighbors['total']), (position + 1, 5))
                    self.assertEqual(neighbors['previous_id'], expected[position - 1] if position else None)
                    self.assertEqual(neighbors['next_id'], expected[position + 1] if position + 1 < 5 else None)
                # The two identical originals share bytes but retain a stable
                # asset-ID order, even when they straddle separate list pages.
                tied = [item['graphic']['id'] for item in saved[2:4]]
                self.assertEqual([identity for identity in expected if identity in tied], sorted(tied))

    def test_size_order_tracks_the_current_source_and_remains_project_and_filter_scoped(self):
        first = self.create(name='Source first.png', data=self.red + b'\0' * 100)
        second = self.create(name='Source second.png', data=self.red + b'\0' * 200)
        ignored = self.create(name='Unrelated.png', data=self.red + b'\0' * 150)
        before = self.service.page(self.admin, self.project, dict(q='Source', sort='size_asc'))
        self.assertEqual([item['id'] for item in before['graphics']], [first['graphic']['id'], second['graphic']['id']])
        self.service.upload_version(self.admin, self.project, first['graphic']['id'],
            dict(operation_id=uuid4().hex, expected_revision=first['graphic']['revision'], kind='source', locale='en'),
            BytesIO(self.red + b'\0' * 300), 'replacement-source.png')
        query = dict(q='Source', sort='size_asc')
        after = self.service.page(self.admin, self.project, query)
        self.assertEqual([item['id'] for item in after['graphics']], [second['graphic']['id'], first['graphic']['id']])
        self.assertEqual(after['graphics'][-1]['source']['size'], len(self.red) + 300)
        outside = self.service.neighbors(self.admin, self.project, ignored['graphic']['id'], query)
        self.assertEqual((outside['position'], outside['total'], outside['next_id']), (None, 2, None))
        with self.service.work(write=True) as work:
            other = work.projects.create(dict(folder='SizeSortOther', name='Other', templates=[]))
            work.projects.patch(other.id, {'allow_graphics': True})
            work.commit()
        foreign = self.service.import_asset(self.admin, other.id,
            dict(operation_id=uuid4().hex, name='Source foreign.png'), BytesIO(self.red), 'foreign.png')
        self.assertEqual(self.service.page(self.admin, other.id, dict(sort='size_asc'))['total'], 1)
        self.assertEqual(self.service.page(self.admin, self.project, query)['total'], 2)
        self.assert_code('not_found', lambda: self.service.neighbors(self.admin, self.project, foreign['graphic']['id'], query))
        for bad in ('size', 'size_asc DESC; DROP TABLE projects', "size_desc' OR 1=1 --", [], 1):
            with self.subTest(bad=bad):
                self.assert_code('invalid', lambda: self.service.page(self.admin, self.project, dict(sort=bad)))
                self.assert_code('invalid', lambda: self.service.neighbors(self.admin, self.project, first['graphic']['id'], dict(sort=bad)))
