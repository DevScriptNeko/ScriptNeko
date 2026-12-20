"""Explicit host commands; no automatic rewriting of production/test requests."""
from contextlib import nullcontext
from types import SimpleNamespace
from uuid import uuid4

from scriptneko.adapters.plugin_administration import PluginAdministrationAdapter
from scriptneko.services.plugin_administration import PluginAdministration


def post_settings(client, url, *, json, **kwargs):
    snapshot = client.get('/api/v1/settings/plugins').json
    row = next((p for p in snapshot.get('plugins', []) if p['id'] == url.rsplit('/', 1)[-1]), {})
    command = dict(revision=row.get('revision', '0' * 64), operation_id=uuid4().hex, values=json)
    return client.post(url, json=command, **kwargs)


class StubIdentity:
    """Standalone transport/lifecycle tests only; real authority tested separately."""
    def work(self, write=False):
        return nullcontext(SimpleNamespace(credentials=None))

    def authorize_credentials(self, credentials, user_id, stamp, session_id):
        assert user_id == 1
        return dict(id=1, role='admin')


def administration(manager, config):
    return PluginAdministration(PluginAdministrationAdapter(manager, config), StubIdentity())


def action_services(manager):
    """Global-action HTTP fixtures only; real project/session authority has integration tests."""
    from flask import session
    from scriptneko.services.plugin_actions import PluginActions
    from scriptneko.adapters.plugin_actions import PluginActionsAdapter
    def authorize(credentials, uid, stamp, token):
        return dict(id=uid, role=session.get('user_role', 'translator'))
    return PluginActions(PluginActionsAdapter(manager), StubIdentity().work, authorize)
