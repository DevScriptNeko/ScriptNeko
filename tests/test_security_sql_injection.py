"""Attack-shaped values stay data across queries, writes and subsequent reads."""
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.services.edits import Actor


PAYLOADS = (
    "' OR 1=1 --", "\" OR 1=1 --", "'; DROP TABLE translator_users; --",
    "' UNION SELECT password_hash FROM translator_users --", "100%_\\literal",
    "x'); UPDATE projects SET name='compromised'; --",
)


class SQLScenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin, self.member = self.app.test_client(), self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = fixture.project_id()
        self.runtime.projects.assign(1, self.project, 2)
        self.runtime.projects.create(1, {'folder': 'Other', 'name': 'Other'})
        for folder in ('Fixture', 'Other'):
            units = [{'unit_id': str(i), 'source_text': value, 'order': i}
                     for i, value in enumerate(PAYLOADS)]
            self.runtime.editing.import_units(Actor(1), *fixture.document(folder, 'a.json'), units)
        self.base = '/api/v1/projects/' + self.project
        self.entry = self.runtime.editing.entries(self.project)[0]

    def state(self):
        with fixture.data().connection() as conn:
            return {
                'users': [tuple(row) for row in conn.execute('SELECT * FROM translator_users ORDER BY id')],
                'projects': [tuple(row) for row in conn.execute('SELECT * FROM projects ORDER BY id')],
                'schema': [tuple(row) for row in conn.execute('SELECT name,sql FROM sqlite_master ORDER BY name')],
                'entry_count': conn.execute('SELECT COUNT(*) FROM translator_editor_entries').fetchone()[0],
            }

    def test_search_literals_do_not_expand_scope_or_execute_sql(self):
        before = self.state()
        for payload in PAYLOADS:
            with self.subTest(payload=payload):
                response = self.member.get(self.base + '/dialogue-search', query_string={'q': payload, 'scope': 'source'})
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json['total'], 1)
                self.assertEqual(response.json['results'][0]['source_text'], payload)
                self.assertEqual(response.json['results'][0]['project_id'], self.project)
                matched = self.member.get(self.base + '/dialogue-matches', query_string={'edited_by': payload})
                self.assertEqual(matched.status_code, 200, matched.json)
                self.assertEqual(matched.json['total'], 0)
        self.assertEqual(self.state(), before)

    def test_identifier_sort_filter_and_pagination_injections_are_rejected(self):
        before = self.state()
        for name in ('scope', 'limit', 'offset', 'snapshot'):
            for payload in PAYLOADS:
                with self.subTest(field=name, payload=payload):
                    response = self.member.get(self.base + '/dialogue-search', query_string={'q': 'hello', name: payload})
                    self.assertEqual(response.status_code, 400, response.json)
        for name in ('sort', 'status', 'category', 'limit', 'offset', 'assigned_to'):
            for payload in PAYLOADS:
                with self.subTest(field=name, payload=payload):
                    response = self.member.get(self.base + '/tasks', query_string={name: payload})
                    self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.state(), before)

    def test_second_order_translation_and_history_keep_literal_values(self):
        before = self.state()
        url = fixture.entry_edit_url('Fixture', self.entry['id'])
        denied = self.member.patch(url, json={
            'operation_id': uuid4().hex, 'expected_revision': 0,
            'changes': {'target_text': PAYLOADS[0]},
        })
        self.assertEqual(denied.status_code, 403, denied.json)
        self.assertEqual(denied.json['code'], 'role_forbidden')
        self.assertEqual(self.state(), before)
        self.runtime.projects.assign(1, self.project, 2, roles=['translator'])
        for revision, payload in enumerate(PAYLOADS):
            response = self.member.patch(url, json={
                'operation_id': uuid4().hex, 'expected_revision': revision,
                'changes': {'target_text': payload},
            })
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(response.json['entries'][0]['target_text'], payload)
        with fixture.data().connection() as conn:
            history = [row[0] for row in conn.execute(
                'SELECT new_text FROM translator_editor_history WHERE entry_id=? ORDER BY id',
                (self.entry['id'],))]
        self.assertEqual(history, list(PAYLOADS))
        self.assertEqual(self.state(), before)

    def test_glossary_and_task_payloads_remain_data_on_readback(self):
        before = self.state()
        glossary = self.admin.get(self.base + '/glossary').json
        terms = [dict(id=str(index), term=value, translation=value, notes=value)
                 for index, value in enumerate(PAYLOADS)]
        response = self.admin.put(self.base + '/glossary', json={'revision': glossary['revision'], 'terms': terms})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.member.get(self.base + '/glossary').json['terms'], terms)
        for payload in PAYLOADS:
            created = self.member.post(self.base + '/tasks', json={
                'command_version': 2, 'operation_id': uuid4().hex,
                'title': payload, 'body': payload,
            })
            self.assertEqual(created.status_code, 200, created.json)
            page = self.member.get(self.base + '/tasks', query_string={'q': payload})
            self.assertEqual(page.status_code, 200, page.json)
            self.assertEqual(page.json['total'], 1)
            self.assertEqual(page.json['tasks'][0]['title'], payload)
        # Project metadata legitimately changes when glossary is replaced.
        after = self.state()
        for key in ('schema', 'users', 'entry_count'):
            self.assertEqual(after[key], before[key])
        self.assertEqual(self.runtime.projects.get(1, fixture.project_id('Other'))['name'], 'Other')


class LocalSQLTests(SQLScenarios, fixture.AppTestCase):
    profile = 'local'


class TeamSQLTests(SQLScenarios, fixture.AppTestCase):
    profile = 'team'
