"""Five work flags share one atomic CAS command without bypassing image review."""
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
import test_project_graphics as graphics_fixture


class GraphicWorkStatusTests(fixture.AppTestCase):
    setUp = graphics_fixture.GraphicsTests.setUp
    create = graphics_fixture.GraphicsTests.create
    localized = graphics_fixture.GraphicsTests.localized
    review = graphics_fixture.GraphicsTests.review
    assert_code = graphics_fixture.GraphicsTests.assert_code

    def command(self, graphic_id, status, **overrides):
        graphic = self.service.read(self.admin, self.project, graphic_id)['graphic']
        current = graphic['localization'] or {}
        return dict(operation_id=uuid4().hex, status=status, expected_revision=current.get('revision', 0),
            expected_graphic_revision=graphic['revision'], expected_source_version_id=graphic['current_source_version_id'],
            expected_version_id=current.get('current_version_id'), expected_review_revision=current.get('current_review_revision'),
            **overrides)

    def change(self, graphic_id, status, actor=None):
        return self.service.localization(actor or self.admin, self.project, graphic_id, 'pl', self.command(graphic_id, status))

    def validate(self, name, value):
        schemas = json.loads((Path(__file__).parents[1] / 'schemas/project-graphics.openapi.json').read_text(encoding='utf-8'))['components']['schemas']
        Draft202012Validator({'$ref': '#/components/schemas/' + name, 'components': {'schemas': schemas}}).validate(value)

    def test_default_and_all_five_statuses_use_current_localization_and_explicit_review_history(self):
        created = self.create()
        identifier = created['graphic']['id']
        self.assertEqual(created['graphic']['status'], 'not_started')
        self.assertIsNone(created['graphic']['localization'])
        for status in ('todo', 'in_progress', 'not_started'):
            result = self.change(identifier, status, self.member)
            self.assertEqual(result['graphic']['status'], status)
            self.assertIsNone(result['localization']['current_review_state'])
            self.assertIsNone(result['localization']['current_review_revision'])
            self.validate('Mutation', result)
        localized = self.localized(created)
        self.assertEqual(localized['graphic']['localization']['current_review_state'], 'draft')
        submitted = self.change(identifier, 'in_review', self.member)
        self.assertEqual(submitted['localization']['current_review_state'], 'in_review')
        approved = self.change(identifier, 'approved')
        self.assertEqual(approved['graphic']['status'], 'approved')
        self.assertEqual(approved['localization']['current_review_revision'], 2)
        self.assertEqual(approved['localization']['approved_version_id'], localized['version']['id'])
        for status in ('todo', 'not_started', 'in_progress', 'in_review'):
            result = self.change(identifier, status, self.member)
            self.assertEqual(result['graphic']['status'], status)
            self.assertEqual(result['localization']['current_review_state'], 'approved')
            self.assertEqual(result['localization']['approved_version_id'], localized['version']['id'])
        self.assertEqual(self.change(identifier, 'approved')['graphic']['status'], 'approved')
        with self.service.work() as work:
            states = [row['state'] for row in work.connection.execute('SELECT state FROM project_graphic_reviews WHERE graphic_id=? ORDER BY revision', (identifier,))]
        self.assertEqual(states, ['in_review', 'approved'], 'Work flags must not forge/revoke historical review decisions')

    def test_approval_is_atomic_for_reviewer_only_and_never_allows_source_or_missing_images(self):
        created = self.create()
        identifier = created['graphic']['id']
        self.assert_code('state', lambda: self.change(identifier, 'approved'))
        self.assert_code('state', lambda: self.change(identifier, 'in_review'))
        self.localized(created)
        self.assert_code('role_forbidden', lambda: self.change(identifier, 'approved', self.member))
        self.runtime.projects.assign(1, self.project, 2, roles=['graphics_reviewer'])
        command = self.command(identifier, 'approved')
        self.validate('LocalizationCommand', command)
        result = self.service.localization(self.member, self.project, identifier, 'pl', command)
        self.assertEqual(result['graphic']['status'], 'approved')
        self.assertEqual(result['localization']['current_review_revision'], 2)
        self.assertEqual(self.service.localization(self.member, self.project, identifier, 'pl', command), result)
        self.assert_code('role_forbidden', lambda: self.change(identifier, 'todo', self.member))
        self.assert_code('role_forbidden', lambda: self.service.localization(self.member, self.project, identifier, 'pl',
            self.command(identifier, 'approved') | {'notes': 'reviewer cannot edit text'}))
        self.runtime.projects.assign(1, self.project, 2, roles=['graphics_editor'])
        self.assert_code('role_forbidden', lambda: self.service.localization(self.member, self.project, identifier, 'pl', command))

    def test_source_change_materializes_todo_and_stale_work_can_progress_but_cannot_be_approved(self):
        created = self.create()
        identifier = created['graphic']['id']
        localized = self.localized(created)
        approved = self.change(identifier, 'approved')
        self.service.upload_version(self.admin, self.project, identifier,
            dict(operation_id=uuid4().hex, expected_revision=approved['graphic']['revision'], kind='source', locale='en'),
            BytesIO(graphics_fixture.png('green')), 'updated-source.png')
        current = self.service.read(self.admin, self.project, identifier)['graphic']
        self.assertEqual(current['status'], 'todo')
        self.assertTrue(current['localization']['stale'])
        self.assertEqual(current['localization']['approved_version_id'], localized['version']['id'])
        for status in ('not_started', 'in_progress', 'todo'):
            result = self.change(identifier, status, self.member)
            self.assertEqual(result['graphic']['status'], status)
            self.assertTrue(result['localization']['stale'])
            self.assertEqual(self.service.page(self.admin, self.project, {'status': status})['total'], 1)
        self.assertEqual(self.service.page(self.admin, self.project, {'status': 'stale'})['total'], 1)
        self.assert_code('conflict', lambda: self.change(identifier, 'in_review', self.member))
        self.assert_code('conflict', lambda: self.change(identifier, 'approved'))
        old_review = localized | {'graphic': current, 'version': localized['version'] | {'review_revision': 2}}
        self.assert_code('conflict', lambda: self.review(old_review, 'in_review'))
        self.assert_code('conflict', lambda: self.review(old_review, 'approved'))
        output, _, manifest = self.service.export(self.admin, self.project, dict(locale='pl', graphic_ids=[identifier], mode='approved', include_originals=False))
        self.addCleanup(output.close)
        self.assertEqual(manifest['files'], [])
        self.assertEqual(manifest['missing'][0]['reason'], 'stale_approved_localization')

    def test_rejection_is_work_todo_while_the_version_retains_its_exact_review_evidence(self):
        created = self.create()
        identifier = created['graphic']['id']
        localized = self.localized(created)
        approved = self.change(identifier, 'approved')
        rejected = self.review(localized | {'graphic': approved['graphic'], 'version': localized['version'] | {'review_revision': 2}}, 'changes_requested', reason='Fix the lettering')
        self.assertEqual(rejected['graphic']['status'], 'todo')
        self.assertEqual(rejected['version']['review_state'], 'changes_requested')
        self.assertEqual(rejected['graphic']['localization']['current_review_state'], 'changes_requested')
        self.assertIsNone(rejected['graphic']['localization']['approved_version_id'])
        self.validate('Mutation', rejected)
        self.assertEqual(self.change(identifier, 'approved')['localization']['current_review_revision'], 5)

    def test_reaffirming_an_approved_current_version_selects_its_exact_delivery_proof(self):
        created = self.create()
        identifier = created['graphic']['id']
        earlier = self.localized(created)
        self.change(identifier, 'approved')
        current = self.localized(created)
        approved = self.change(identifier, 'approved')
        rejected = self.review(earlier | {'version': earlier['version'] | {'review_revision': 2}},
                               'changes_requested', reason='Recheck previous version')
        resubmitted = self.review(rejected, 'in_review')
        old_delivery = self.review(resubmitted, 'approved')
        self.assertEqual(old_delivery['graphic']['localization']['approved_version_id'], earlier['version']['id'])
        final = self.change(identifier, 'approved')
        self.assertEqual(final['localization']['approved_version_id'], current['version']['id'])
        self.assertEqual(final['localization']['current_review_revision'], approved['localization']['current_review_revision'])
        with self.service.work() as work:
            self.assertEqual(work.graphics.version(self.project, identifier, earlier['version']['id'])['review_state'], 'approved')
            self.assertEqual(work.connection.execute("SELECT count(*) FROM project_graphic_activity WHERE graphic_id=? AND action='approval_reaffirmed'", (identifier,)).fetchone()[0], 1)

    def test_status_cas_and_exact_retry_protect_version_review_source_and_work_revision(self):
        created = self.create()
        identifier = created['graphic']['id']
        self.localized(created)
        command = self.command(identifier, 'todo')
        result = self.service.localization(self.member, self.project, identifier, 'pl', command)
        self.assertEqual(self.service.localization(self.member, self.project, identifier, 'pl', command), result)
        self.assert_code('operation_conflict', lambda: self.service.localization(self.member, self.project, identifier, 'pl', command | {'status': 'in_progress'}))
        self.assert_code('conflict', lambda: self.service.localization(self.member, self.project, identifier, 'pl', command | {'operation_id': uuid4().hex}))
        for key, invalid in (('expected_graphic_revision', 0), ('expected_source_version_id', uuid4().hex),
                             ('expected_version_id', uuid4().hex), ('expected_review_revision', 99)):
            guarded = self.command(identifier, 'in_progress') | {key: invalid}
            self.assert_code('conflict', lambda: self.service.localization(self.member, self.project, identifier, 'pl', guarded))
        for missing in ('expected_graphic_revision', 'expected_source_version_id', 'expected_version_id', 'expected_review_revision'):
            body = self.command(identifier, 'todo')
            del body[missing]
            self.assert_code('invalid', lambda: self.service.localization(self.member, self.project, identifier, 'pl', body))
        for invalid in ('stale', 'changes_requested', 'done', [], None):
            body = self.command(identifier, 'todo') | {'status': invalid}
            self.assert_code('invalid', lambda: self.service.localization(self.member, self.project, identifier, 'pl', body))

    def test_status_and_review_transaction_rollback_publishes_nothing(self):
        created = self.create()
        identifier = created['graphic']['id']
        self.localized(created)
        before = self.service.read(self.admin, self.project, identifier)
        event_count = len(self.events)
        with self.assertRaises(RuntimeError), self.service.work(write=True) as work:
            self.service.localization_in_work(work, self.admin, self.project, identifier, 'pl', self.command(identifier, 'approved'))
            raise RuntimeError('outer transaction failed')
        self.assertEqual(self.service.read(self.admin, self.project, identifier), before)
        self.assertEqual(len(self.events), event_count)
        with self.service.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_reviews WHERE graphic_id=?', (identifier,)).fetchone()[0], 0)

    def test_http_reviewer_status_uses_the_same_command_and_active_project_boundary(self):
        created = self.create()
        identifier = created['graphic']['id']
        self.localized(created)
        self.runtime.projects.assign(1, self.project, 2, roles=['graphics_reviewer'])
        client = self.runtime.app.test_client()
        fixture.authenticate(client, admin=False)
        url = f'/api/v1/projects/{self.project}/graphics/{identifier}/localizations/pl'
        response = client.patch(url, json=self.command(identifier, 'approved'))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['graphic']['status'], 'approved')
        self.validate('Mutation', response.json)
        denied = client.patch(url, json=self.command(identifier, 'todo'))
        self.assertEqual(denied.status_code, 403, denied.json)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(client.patch(url, json=self.command(identifier, 'approved')).status_code, 403)
