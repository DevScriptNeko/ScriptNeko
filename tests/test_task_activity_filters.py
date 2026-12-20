"""Task history filters use the entire current ACL-scoped database aggregate."""
import json
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlencode

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from test_tasks_v3 import Scenarios as TaskFixtures


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create
    task = TaskFixtures.task
    update = TaskFixtures.update

    def read(self, url, client=None, **query):
        response = (client or self.admin).get(url + '/activity?' + urlencode(query))
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def test_filtered_last_pages_limits_and_literal_decoded_values(self):
        _, url = self.task(title='History original — Zażółć GĘŚLĄ jaźń Straße')
        literal = 'Value_37% a"b\\c <literal> 한글'
        self.assertEqual(self.update(url, labels=[literal]).status_code, 200)
        for revision in range(1, 33):
            self.assertEqual(self.update(url, progress=revision, expected_revision=revision).status_code, 200)
        for limit, expected in ((10, (30, 4)), (25, (25, 9)), (50, (0, 34))):
            page = self.read(url, limit=limit)
            self.assertEqual((page['total'], page['offset'], len(page['activity'])), (34, *expected))
            self.assertEqual([row['id'] for row in page['activity']], sorted(row['id'] for row in page['activity']))
            self.assertEqual(self.read(url, limit=limit, offset=999)['offset'], expected[0])
        for query in ('_37%', 'a"b\\c', '<literal>', '한글', 'ZAŻÓŁĆ gęślą JAŹŃ strasse'):
            result = self.read(url, q=query, limit=10)
            self.assertEqual((result['total'], result['offset'], len(result['activity'])), (1, 0, 1), query)
        self.assertEqual(self.read(url, q="%' OR 1=1 --")['total'], 0)
        self.assertEqual(self.read(url, q='absent')['activity'], [])
        self.assertEqual(self.read(url, q='absent')['offset'], 0)

    def test_author_facet_is_independent_of_page_filters_and_renames(self):
        _, url = self.task()
        for index in range(12):
            response = self.member.post(url+'/comments', json=dict(text='Reply '+str(index), operation_id=uuid4().hex))
            self.assertEqual(response.status_code, 200, response.json)
        latest = self.read(url, limit=10)
        self.assertEqual({row['user_id'] for row in latest['activity']}, {2})
        self.assertEqual({row['user_id'] for row in latest['authors']}, {1, 2})
        filtered = self.read(url, user_id=1, q='not found', limit=10)
        self.assertEqual(filtered['total'], 0)
        self.assertEqual(filtered['authors'], latest['authors'])
        self.assertEqual(self.read(url, user_id=2, limit=10)['total'], 12)
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET username=? WHERE id=2', ('Renamed literal <member>',))
        reply = self.member.post(url+'/comments', json=dict(text='After rename', operation_id=uuid4().hex))
        self.assertEqual(reply.status_code, 200, reply.json)
        authors = self.read(url)['authors']
        self.assertEqual([row for row in authors if row['user_id']==2], [dict(user_id=2, username='Renamed literal <member>')])

    def test_utc_date_boundaries_compound_filters_and_anonymous_actors(self):
        identity, url = self.task(title='Created boundary')
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        changed = self.update(url, client=self.guest, status='in_progress')
        self.assertEqual(changed.status_code, 200, changed.json)
        self.assertEqual(self.update(url, expected_revision=1, priority='urgent').status_code, 200)
        with fixture.data().connection() as conn:
            ids = [row[0] for row in conn.execute('SELECT id FROM task_activity WHERE task_id=? ORDER BY id', (identity,))]
            for entry, timestamp in zip(ids, ('2026-10-05 23:59:59', '2026-10-06 00:00:00', '2026-10-07 00:00:00')):
                conn.execute('UPDATE task_activity SET created_at=? WHERE task_id=? AND id=?', (timestamp, identity, entry))
        result = self.read(url, since='2026-10-06T00:00:00Z', until='2026-10-07T00:00:00Z', user_id='anonymous', q='in_progress')
        self.assertEqual((result['total'], len(result['activity'])), (1, 1))
        self.assertIsNone(result['activity'][0]['user_id'])
        self.assertEqual(self.read(url, since='2026-10-07T00:00:00Z')['total'], 1)
        self.assertEqual(self.read(url, until='2026-10-06T00:00:00Z')['total'], 1)

    def test_invalid_unknown_repeated_and_unbounded_queries_are_rejected(self):
        _, url = self.task()
        for query in ('around=1', 'unknown=1', 'q=a&q=b', 'user_id=0', 'user_id=true', 'user_id=',
                      'user_id='+str(10**30), 'limit=101', 'limit=0', 'since=2026-02-30T00:00:00Z',
                      'since=2026-10-06', 'since=2026-10-06T00:00:00%2B02:00', 'until=0000-01-01T00:00:00Z',
                      'since=2026-10-06T00:00:00Z&until=2026-10-06T00:00:00Z',
                      'since=2026-10-07T00:00:00Z&until=2026-10-06T00:00:00Z', 'q='+('a'*201), 'q=%00'):
            response = self.admin.get(url+'/activity?'+query)
            self.assertEqual((response.status_code, response.json['code']), (400, 'invalid'), query)

    def test_current_acl_task_scope_schema_and_read_only_receipts(self):
        identity, url = self.task(title='Private task literal')
        other, other_url = self.task(title='Unrelated task secret')
        response = self.read(url, q='Unrelated')
        self.assertEqual(response['total'], 0)
        self.assertEqual(self.read(other_url, q='Unrelated')['total'], 1)
        spec = json.loads((Path(__file__).resolve().parents[1]/'schemas/tasks.openapi.json').read_text(encoding='utf-8'))
        Draft202012Validator(spec['components']['schemas']['ActivityPage'] | {'components': spec['components']}).validate(response)
        before = self.admin.get(url).json['task']
        with fixture.data().connection() as conn:
            receipt_count = conn.execute('SELECT COUNT(*) FROM task_operations').fetchone()[0]
        self.read(url, limit=25, user_id=1, q='Private', since='2020-01-01T00:00:00Z')
        self.assertEqual(self.admin.get(url).json['task'], before)
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_operations').fetchone()[0], receipt_count)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        denied = self.member.get(url+'/activity?user_id=1&q=Private')
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn('authors', denied.json)
        self.assertNotIn('activity', denied.json)
        foreign = self.admin.get(f'/api/v1/projects/not-the-project/tasks/{identity}/activity')
        self.assertEqual(foreign.status_code, 404)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
