"""Ordered overlapping HTTP requests, independent admin sessions, real SQLite."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from threading import Event, local
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.adapters.persistence.sqlite import UnitOfWork


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.first = self.app.test_client()
        fixture.authenticate(self.first)
        self.other_id = fixture.data().user('other-admin', 'fixture-password', 'admin')
        self.second = self.app.test_client()
        with self.second.session_transaction() as session:
            session.update(fixture.seed_session(fixture.credential_user(self.other_id)))
        self.project = fixture.project_id()
        self.url = '/api/v1/projects/' + self.project
        self.folder = self.runtime.paths.projects / 'Fixture'
        self.file = self.folder / 'a.json'
        self.file.write_text(json.dumps({'entries':[{'id':'one','text':'Hello'}]}))
        fixture.data().grant(2, 'Fixture', 1)
        self.roles = local()

    def delete(self, client, files=True):
        return client.delete(self.url, json={'delete_folder':files})

    def submit(self, client):
        return client.post(self.url + '/translation-jobs', json={
            'file_key':'a.json', 'action':'create', 'previous_job_id':None,
            'revision':None, 'confirm_retry':False, 'operation_id':uuid4().hex})

    def assert_retired(self, *, files):
        self.assertEqual(self.first.get(self.url).status_code, 404)
        self.assertEqual(self.file.exists(), not files)
        self.assertFalse(fixture.project_member(2, 'Fixture'))
        self.assertEqual(self.first.get('/api/v1/projects').json['total'], 0)
        self.assertNotIn('Fixture', self.first.get('/api/v1/dashboard').json['projects'])
        self.assertFalse(self.runtime.project_retirements.paths(self.project)[0].exists())

    def jobs_count(self):
        with self.runtime.edit_work() as work:
            return work.connection.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0]

    @contextmanager
    def paused(self, owner, name, action, *, after=False):
        entered, release = Event(), Event()
        original = getattr(owner, name)
        def held(*args, **kwargs):
            result = original(*args, **kwargs) if after else None
            if getattr(self.roles, 'name', None) == 'first':
                entered.set()
                if not release.wait(15):
                    raise AssertionError('Retirement concurrency fixture timed out')
            return result if after else original(*args, **kwargs)
        def run():
            self.roles.name = 'first'
            return action()
        with patch.object(owner, name, held), ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(run)
            try:
                self.assertTrue(entered.wait(15), 'First request did not reach the boundary')
                yield future, release, pool
            finally:
                release.set()

    def overlap(self, pool, release, action):
        attempted = Event()
        enter = UnitOfWork.__enter__
        operation = self.runtime.project_retirements.operation
        def observed_enter(work):
            if work.write and getattr(self.roles, 'name', None) == 'second':
                attempted.set()
            return enter(work)
        def observed_operation(*args):
            if getattr(self.roles, 'name', None) == 'second':
                attempted.set()
            return operation(*args)
        def run():
            self.roles.name = 'second'
            return action()
        with patch.object(UnitOfWork, '__enter__', observed_enter), \
                patch.object(self.runtime.project_retirements, 'operation', observed_operation):
            future = pool.submit(run)
            try:
                self.assertTrue(attempted.wait(15), 'Second request did not attempt the write boundary')
                self.assertFalse(future.done())
            finally:
                release.set()
            return future.result(timeout=15)

    def opposite_deletes(self, first_files):
        with self.paused(ProjectsRepository, 'retire', lambda:self.delete(self.first, first_files)) as (first, release, pool):
            second = self.overlap(pool, release, lambda:self.delete(self.second, not first_files))
            self.assertEqual(first.result(timeout=15).status_code, 204)
        self.assertEqual(second.status_code, 404)
        self.assert_retired(files=first_files)

    def test_retain_wins_over_concurrent_delete_files(self):
        self.opposite_deletes(False)

    def test_delete_files_wins_over_concurrent_retain(self):
        self.opposite_deletes(True)

    def test_retirement_wins_over_waiting_status_write(self):
        with self.paused(ProjectsRepository, 'retire', lambda:self.delete(self.first)) as (first, release, pool):
            second = self.overlap(pool, release, lambda:self.second.patch(self.url+'/status', json={'status':'paused'}))
            self.assertEqual(first.result(timeout=15).status_code, 204)
        self.assertEqual(second.status_code, 404)
        self.assert_retired(files=True)

    def test_status_write_then_retirement_never_resurrects_metadata(self):
        with self.paused(ProjectsRepository, 'patch', lambda:self.first.patch(self.url+'/status', json={'status':'paused'})) as (first, release, pool):
            second = self.overlap(pool, release, lambda:self.delete(self.second))
            self.assertEqual(first.result(timeout=15).status_code, 200)
        self.assertEqual(second.status_code, 204)
        self.assert_retired(files=True)

    def test_committing_job_blocks_waiting_retirement(self):
        preparation = self.runtime.job_submissions.preparation
        with self.paused(preparation, 'publish', lambda:self.submit(self.first), after=True) as (first, release, pool):
            second = self.overlap(pool, release, lambda:self.delete(self.second))
            response = first.result(timeout=15)
            self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(second.status_code, 409, second.json)
        self.assertEqual(self.jobs_count(), 1)
        self.assertEqual(self.first.get(self.url).status_code, 200)
        self.assertTrue(self.file.is_file())
        self.assertTrue(fixture.project_member(2, 'Fixture'))

    def retirement_during_preparation(self, files):
        preparation = self.runtime.job_submissions.preparation
        with self.paused(preparation, 'prepare', lambda:self.submit(self.first), after=True) as (first, release, _):
            self.assertEqual(self.delete(self.second, files).status_code, 204)
            release.set()
            response = first.result(timeout=15)
        self.assertEqual(response.status_code, 404, response.json)
        self.assertEqual(self.jobs_count(), 0)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM job_submission_operations').fetchone()[0], 0)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_entries').fetchone()[0], 0)
        self.assert_retired(files=files)

    def test_retirement_rejects_prepared_job_even_when_source_is_retained(self):
        self.retirement_during_preparation(False)

    def test_retirement_rejects_prepared_job_after_source_is_removed(self):
        self.retirement_during_preparation(True)

    def test_retirement_rechecks_admin_after_initial_authorization(self):
        with self.paused(self.runtime.project_retirements, 'operation', lambda:self.delete(self.second)) as (first, release, _):
            fixture.data().account_role(self.other_id, 'translator')
            release.set()
            self.assertEqual(first.result(timeout=15).status_code, 403)
        self.assertEqual(self.first.get(self.url).status_code, 200)
        self.assertTrue(self.file.is_file())
        self.assertTrue(fixture.project_member(2, 'Fixture'))

    def queue_command(self):
        command = {'operation_id':uuid4().hex}
        response = self.first.post('/api/v1/job-queue/start', json=command)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['pending'], 1)
        return command

    def test_global_start_rejects_project_retired_after_preparation(self):
        command = self.queue_command()
        with self.paused(self.runtime.queue_starts.preparation, 'prepare',
                         lambda:self.first.post('/api/v1/job-queue/start', json=command), after=True) as (first, release, _):
            self.assertEqual(self.delete(self.second, False).status_code, 204)
            release.set()
            response = first.result(timeout=15)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual((response.json['started'], response.json['rejected']), (0, 1))
        replay = self.first.post('/api/v1/job-queue/start', json=command)
        self.assertEqual(replay.json, response.json)
        self.assertEqual(self.jobs_count(), 0)
        self.assert_retired(files=False)

    def test_global_start_committing_job_blocks_retirement(self):
        command = self.queue_command()
        with self.paused(self.runtime.queue_starts.preparation, 'publish',
                         lambda:self.first.post('/api/v1/job-queue/start', json=command), after=True) as (first, release, pool):
            second = self.overlap(pool, release, lambda:self.delete(self.second))
            response = first.result(timeout=15)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['started'], 1)
        self.assertEqual(second.status_code, 409, second.json)
        self.assertEqual(self.jobs_count(), 1)
        self.assertTrue(self.file.is_file())

    def test_global_start_rechecks_module_revocation_after_preparation(self):
        command = self.queue_command()
        service = self.runtime.module_access
        with self.paused(self.runtime.queue_starts.preparation, 'prepare',
                         lambda:self.first.post('/api/v1/job-queue/start', json=command), after=True) as (first, release, _):
            before = service.read(1, 'project', self.project)
            service.update(1, 'project', self.project, dict(operation_id=uuid4().hex,
                revision=before['revision'], modules=before['modules'] | {'translation': False}))
            release.set()
            response = first.result(timeout=15)
        self.assertEqual(response.status_code, 403, response.json)
        self.assertEqual(response.json['code'], 'forbidden')
        retry = self.first.post('/api/v1/job-queue/start', json=command)
        self.assertEqual(retry.status_code, 403, retry.json)
        self.assertEqual(self.jobs_count(), 0)
        with self.runtime.edit_work() as work:
            item = work.connection.execute('SELECT state,error_code,job_id FROM queue_start_items').fetchall()
            self.assertEqual([tuple(row) for row in item], [('pending', None, None)])
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_entries').fetchone()[0], 0)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0], 0)
        self.assertEqual(self.first.get(self.url).status_code, 200)
        self.assertTrue(self.file.is_file())


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
