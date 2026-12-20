"""Overlapping account/ACL commands with real SQLite and independent sessions."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event, local
from unittest.mock import patch
import time

from itsdangerous.timed import TimestampSigner

import test_plugin_app as fixture
from scriptneko.adapters.persistence.accounts import AccountsRepository
from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.adapters.persistence.sqlite import UnitOfWork


class Scenarios:
    def setUp(self):
        # These cases exercise overlapping account writes, not cookie age.
        # Keep VM wall-clock corrections from discarding synthetic signed cookies.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.first = self.app.test_client()
        fixture.authenticate(self.first)
        self.other_id = fixture.data().user('other-admin', 'fixture-password', 'admin')
        self.second = self.app.test_client()
        with self.second.session_transaction() as session:
            session.update(fixture.seed_session(fixture.credential_user(self.other_id)))
        self.member = self.app.test_client()
        fixture.authenticate(self.member, admin=False)
        self.project = '/api/v1/projects/' + fixture.project_id()
        self.membership = self.project + '/members/2'
        self.roles = local()

    @contextmanager
    def paused(self, owner, name, action):
        entered, release = Event(), Event()
        original = getattr(owner, name)

        def held(*args, **kwargs):
            if getattr(self.roles, 'name', None) == 'first':
                entered.set()
                if not release.wait(15):
                    raise AssertionError('Account concurrency fixture timed out')
            return original(*args, **kwargs)

        def run():
            self.roles.name = 'first'
            return action()

        with patch.object(owner, name, held), ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(run)
            try:
                self.assertTrue(entered.wait(15), 'Request did not reach the boundary')
                yield future, release, pool
            finally:
                release.set()

    def overlap(self, pool, release, action):
        attempted = Event()
        enter = UnitOfWork.__enter__

        def observed(work):
            if work.write and getattr(self.roles, 'name', None) == 'second':
                attempted.set()
            return enter(work)

        def run():
            self.roles.name = 'second'
            return action()

        with patch.object(UnitOfWork, '__enter__', observed):
            future = pool.submit(run)
            try:
                self.assertTrue(attempted.wait(15), 'Second request did not attempt a write')
                self.assertFalse(future.done())
            finally:
                release.set()
            return future.result(timeout=15)

    def active(self, client, active, uid=2):
        return client.put(f'/api/v1/users/{uid}/activation', json={'active': active})

    def password(self, client, password):
        return client.put('/api/v1/users/2/password', json={'password': password})

    def activation_order(self, initial):
        with self.paused(AccountsRepository, 'activate', lambda: self.active(self.first, initial)) as (first, release, pool):
            second = self.overlap(pool, release, lambda: self.active(self.second, not initial))
            self.assertEqual(first.result(timeout=15).status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.first.get('/api/v1/users/2').json['is_active'], not initial)
        self.assertEqual(self.member.get('/api/v1/account').status_code, 401)

    def test_deactivate_then_activate_keeps_old_session_revoked(self):
        self.activation_order(False)

    def test_activate_then_deactivate_revokes_session(self):
        self.activation_order(True)

    def test_last_password_commit_wins_and_revokes_old_session(self):
        with self.paused(AccountsRepository, 'password', lambda: self.password(self.first, 'first-fixture-password')) as (first, release, pool):
            second = self.overlap(pool, release, lambda: self.password(self.second, 'second-password'))
            self.assertEqual(first.result(timeout=15).status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertIsNone(fixture.verify_credentials('fixture-member', 'first-fixture-password'))
        self.assertIsNotNone(fixture.verify_credentials('fixture-member', 'second-password'))
        self.assertEqual(self.member.get('/api/v1/account').status_code, 401)

    def test_password_reset_does_not_reactivate_disabled_account(self):
        with self.paused(AccountsRepository, 'activate', lambda: self.active(self.first, False)) as (first, release, pool):
            second = self.overlap(pool, release, lambda: self.password(self.second, 'replacement-password'))
            self.assertEqual(first.result(timeout=15).status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertIsNone(fixture.verify_credentials('fixture-member', 'replacement-password'))
        self.assertEqual(self.member.get('/api/v1/account').status_code, 401)
        self.assertEqual(self.active(self.second, True).status_code, 200)
        self.assertIsNotNone(fixture.verify_credentials('fixture-member', 'replacement-password'))
        self.assertEqual(self.member.get('/api/v1/account').status_code, 401)

    def test_admins_cannot_deactivate_each_other_and_leave_no_active_admin(self):
        with self.paused(AccountsRepository, 'activate', lambda: self.active(self.first, False, self.other_id)) as (first, release, pool):
            second = self.overlap(pool, release, lambda: self.active(self.second, False, 1))
            self.assertEqual(first.result(timeout=15).status_code, 200)
        self.assertEqual(second.status_code, 401)
        self.assertTrue(self.first.get('/api/v1/users/1').json['is_active'])

    def actor_changed_before_write(self, service, method, action, *, demote):
        with self.paused(service, method, action) as (first, release, _):
            if demote:
                # No public account-role endpoint; fixture models external administration.
                fixture.data().account_role(self.other_id, 'translator')
            else:
                self.assertEqual(self.active(self.first, False, self.other_id).status_code, 200)
            release.set()
            self.assertEqual(first.result(timeout=15).status_code, 403 if demote else 401)

    def test_account_creation_rechecks_demoted_actor(self):
        self.actor_changed_before_write(self.runtime.accounts, 'work', lambda: self.second.post(
            '/api/v1/users', json={'username': 'rejected-user', 'password': 'fixture-password'}), demote=True)
        self.assertNotIn('rejected-user', [u['username'] for u in self.first.get('/api/v1/users').json['items']])

    def test_password_reset_rechecks_deactivated_actor(self):
        before = fixture.credential_user(2)['password_hash']
        self.actor_changed_before_write(self.runtime.accounts, 'work', lambda: self.password(self.second, 'rejected-password'), demote=False)
        self.assertEqual(fixture.credential_user(2)['password_hash'], before)
        self.assertEqual(self.member.get('/api/v1/account').status_code, 200)

    def test_activation_rechecks_demoted_actor(self):
        self.actor_changed_before_write(self.runtime.accounts, 'work', lambda: self.active(self.second, False), demote=True)
        self.assertTrue(self.first.get('/api/v1/users/2').json['is_active'])

    def access(self, client, grant):
        return client.put(self.membership) if grant else client.delete(self.membership)

    def membership_order(self, initial):
        self.assertEqual(self.first.put(self.membership + '/roles', json={'roles': ['editor']}).status_code, 200)
        method = 'grant' if initial else 'revoke'
        with self.paused(ProjectsRepository, method, lambda: self.access(self.first, initial)) as (first, release, pool):
            second = self.overlap(pool, release, lambda: self.access(self.second, not initial))
            self.assertEqual(first.result(timeout=15).status_code, 204)
        self.assertEqual(second.status_code, 204)
        self.assertEqual(fixture.project_member(2, 'Fixture'), not initial)
        self.assertEqual(self.first.get(self.membership + '/roles').json['roles'], ['editor'])
        self.assertEqual(self.member.get(self.project).status_code, 404 if initial else 200)

    def test_grant_then_revoke_preserves_roles_without_access(self):
        self.membership_order(True)

    def test_revoke_then_grant_restores_access_with_roles(self):
        self.membership_order(False)

    def roles_order(self, first_roles, second_roles):
        with self.paused(ProjectsRepository, 'set_roles', lambda: self.first.put(self.membership + '/roles', json={'roles': first_roles})) as (first, release, pool):
            second = self.overlap(pool, release, lambda: self.second.put(self.membership + '/roles', json={'roles': second_roles}))
            self.assertEqual(first.result(timeout=15).status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.first.get(self.membership + '/roles').json['roles'], second_roles)
        self.assertEqual(fixture.project_member(2, 'Fixture'), bool(second_roles))
        self.assertEqual(self.member.get(self.project).status_code, 200 if second_roles else 404)

    def test_roles_then_clear_removes_access_atomically(self):
        self.roles_order(['editor'], [])

    def test_clear_then_roles_restores_access_atomically(self):
        self.roles_order([], ['proofreader'])

    def test_role_replacement_rechecks_demoted_actor(self):
        self.actor_changed_before_write(self.runtime.projects, 'unit_of_work', lambda: self.second.put(
            self.membership + '/roles', json={'roles': ['editor']}), demote=True)
        self.assertFalse(fixture.project_member(2, 'Fixture'))
        self.assertEqual(self.first.get(self.membership + '/roles').json['roles'], [])

    def test_grant_rechecks_deactivated_actor(self):
        self.actor_changed_before_write(self.runtime.projects, 'unit_of_work', lambda: self.access(self.second, True), demote=False)
        self.assertFalse(fixture.project_member(2, 'Fixture'))

    def test_revoke_rechecks_demoted_actor(self):
        self.access(self.first, True)
        self.actor_changed_before_write(self.runtime.projects, 'unit_of_work', lambda: self.access(self.second, False), demote=True)
        self.assertTrue(fixture.project_member(2, 'Fixture'))

    def test_grant_rejects_target_deactivated_after_http_precheck(self):
        with self.paused(self.runtime.projects, 'unit_of_work', lambda: self.access(self.first, True)) as (first, release, _):
            self.assertEqual(self.active(self.second, False).status_code, 200)
            release.set()
            self.assertEqual(first.result(timeout=15).status_code, 404)
        self.assertFalse(fixture.project_member(2, 'Fixture'))

    def deactivated_target_roles(self, roles):
        self.assertEqual(self.first.put(self.membership + '/roles', json={'roles': ['editor']}).status_code, 200)
        with self.paused(self.runtime.projects, 'unit_of_work', lambda: self.first.put(
                self.membership + '/roles', json={'roles': roles})) as (first, release, _):
            self.assertEqual(self.active(self.second, False).status_code, 200)
            release.set()
            self.assertEqual(first.result(timeout=15).status_code, 404 if roles else 200)
        self.assertEqual(self.first.get(self.membership + '/roles').json['roles'], ['editor'] if roles else [])
        self.assertEqual(fixture.project_member(2, 'Fixture'), bool(roles))
        self.assertEqual(self.member.get('/api/v1/account').status_code, 401)

    def test_deactivated_target_rejects_new_roles_without_partial_write(self):
        self.deactivated_target_roles(['proofreader'])

    def test_deactivated_target_can_still_have_roles_and_access_removed(self):
        self.deactivated_target_roles([])


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
