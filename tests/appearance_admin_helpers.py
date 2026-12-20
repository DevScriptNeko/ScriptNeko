"""Appearance HTTP fixtures use explicit commands and a standalone identity stub."""
from uuid import uuid4
from plugin_admin_helpers import StubIdentity
from scriptneko.adapters.appearance_settings import AppearanceSettingsStore
from scriptneko.services.appearance_settings import AppearanceSettings


def administration(registry, config):
    return AppearanceSettings(AppearanceSettingsStore(registry, config), StubIdentity())


def select_template(client, template, **kwargs):
    snapshot = client.get('/api/v1/settings/appearance', headers={'X-Requested-With': 'XMLHttpRequest'}).json or {}
    return client.post('/api/v1/settings/appearance', json=dict(
        revision=snapshot.get('revision', '0' * 64), operation_id=uuid4().hex,
        values={'template': template}), **kwargs)
