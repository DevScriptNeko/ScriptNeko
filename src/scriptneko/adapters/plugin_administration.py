"""Plugin lifecycle and atomic configuration/receipt storage for administration."""
import copy
import hashlib
import hmac
import json
import logging
import re
import secrets

from scriptneko.game_assets.profile_ids import canonical_profile_id, legacy_profile_id
from scriptneko.sdk import PluginError
from scriptneko.sdk.contracts import _invoke
from scriptneko.sdk._scope import invocation_scope
from scriptneko.adapters.provider_snapshots import translation_models
from scriptneko.services.plugin_administration import DEFAULT
from scriptneko.services.projects import ProjectError

STATE = 'PLUGIN_ADMIN_STATE'
LOG = logging.getLogger(__name__)


class PluginAdministrationAdapter:
    def __init__(self, manager, config, *, game_assets=None, formats=None):
        self.manager, self.config = manager, config
        self.game_assets, self.formats = game_assets, formats

    def _record(self, resource):
        if resource not in self.manager.records:
            raise ProjectError('not_found', 'Plugin not found')
        return self.manager.records[resource]

    def lock(self, resource, values):
        if resource == DEFAULT:
            if set(values) != {'provider'} or not isinstance(values['provider'], str):
                raise ProjectError('invalid', 'Expected provider ID')
            pid = values['provider']
        else:
            pid = resource
            if set(values) - {'settings', 'enabled'} or ('enabled' in values and type(values['enabled']) is not bool):
                raise ProjectError('invalid', 'Expected settings and boolean enabled')
        self._record(pid)
        return self.manager.plugin_lock(pid)

    def _digest(self, data, value):
        # Revisions cover secrets without exposing a reusable unkeyed secret hash.
        return hmac.new(data['SECRET_KEY'].encode('utf-8'),
                        json.dumps(value, sort_keys=True, separators=(',', ':'),
                                   ensure_ascii=False, allow_nan=False).encode('utf-8'), hashlib.sha256).hexdigest()

    def _plugin_entry(self, data, resource):
        entries = data.get('PLUGINS', {})
        if resource not in entries and legacy_profile_id(resource) in entries:
            # Only the effective enabled flag carries over. Settings and signed
            # command receipts belong exclusively to their original provider.
            return {'enabled': self.manager.enabled(resource, data)}
        return entries.get(resource, {})

    def _snapshot(self, data, resource):
        states = data.get(STATE, {})
        if not isinstance(states, dict):
            raise ProjectError('unavailable', 'Plugin command state is unreadable')
        state = states.get(resource)
        if resource in states and (
            not isinstance(state, dict) or set(state) != {'nonce', 'receipt'}
            or not isinstance(state['nonce'], str) or not re.fullmatch('[0-9a-f]{64}', state['nonce'])
            or not isinstance(state['receipt'], dict)
            or set(state['receipt']) != {'actor', 'operation_id', 'fingerprint', 'revision'}
            or type(state['receipt']['actor']) is not int
            or not isinstance(state['receipt']['operation_id'], str)
            or not re.fullmatch('[A-Za-z0-9_-]{16,128}', state['receipt']['operation_id'])
            or any(not isinstance(state['receipt'][key], str) or not re.fullmatch('[0-9a-f]{64}', state['receipt'][key])
                   for key in ('fingerprint', 'revision'))
        ):
            raise ProjectError('unavailable', 'Plugin receipt is unreadable; repair configuration')
        if resource == DEFAULT:
            values = data.get('DEFAULT_TRANSLATION_PROVIDER', '')
        else:
            manifest = self._record(resource)['manifest']
            values = [manifest, self._plugin_entry(data, resource)]
        revision = self._digest(data, [resource, values, state['nonce'] if state else None])
        return revision, state

    def _check(self, data, resource, actor, command):
        revision, state = self._snapshot(data, resource)
        fingerprint = self._digest(data, [resource, actor, command])
        receipt = state['receipt'] if state else None
        if receipt and receipt['operation_id'] == command['operation_id']:
            if receipt['actor'] != actor or receipt['fingerprint'] != fingerprint:
                raise ProjectError('conflict', 'Operation identity was already used')
            if receipt['revision'] != revision:
                raise ProjectError('conflict', 'Plugin settings changed after the operation')
            return True
        if command['revision'] != revision:
            raise ProjectError('conflict', 'Plugin settings changed; reload before saving')
        return False

    def check(self, resource, actor, command):
        with self.config.lock:
            return self._check(self.config.get_all(), resource, actor, command)

    def catalog(self):
        # Settle pending settings migrations before capturing values and revision.
        failures = {}
        for pid in self.manager.records:
            try:
                self.manager.settings(pid)
            except Exception:
                LOG.error('plugin_settings_read_failed [%s]', pid)
                failures[pid] = 'Plugin configuration unavailable; check migration instructions.'
        data = self.config.get_all()
        rows = []
        for pid, record in self.manager.records.items():
            manifest = record['manifest']
            try:
                values = self.manager.settings(pid, data) if pid not in failures else {}
            except Exception:
                failures[pid] = 'Plugin configuration unavailable; check migration instructions.'
                values = {}
            fields = copy.deepcopy(manifest.get('settings', {}))
            suggestions = translation_models(manifest)
            if suggestions:
                fields['model']['suggestions'] = suggestions
            for key, field in fields.items():
                if field['type'].startswith('secret'):
                    field.pop('default', None)
                    field['configured'] = bool(values.pop(key, None))
            rows.append(dict(id=pid, name=manifest['name'], version=manifest['version'],
                revision=self._snapshot(data, pid)[0], enabled=self.manager.enabled(pid, data),
                capabilities=manifest.get('capabilities', []), fields=fields, values=values,
                error=record['error'] or record['shutdown_error'] or failures.get(pid),
                actions=[a for a in manifest.get('actions', []) if a.get('scope') == 'global'],
                description=manifest.get('description', ''), status_action=manifest.get('status_action'),
                registrations={key: list(manifest.get(key, [])) for key in
                    ('formats', 'archive_codecs', 'package_codecs', 'image_codecs', 'game_profiles')}))
        return dict(success=True, plugins=rows, errors=self.manager.discovery_errors,
                    default_provider=self.manager.default_provider(data), default_revision=self._snapshot(data, DEFAULT)[0])

    def profile_catalog(self, query):
        from scriptneko.game_assets.catalog import (
            ProfileCatalogError, read_profile_catalog, release_metadata, release_search_text,
        )
        data = self.config.get_all()
        rows = []
        needle = query['q'].strip().casefold()
        requested = query['plugin_id']
        if requested not in self.manager.records:
            requested = canonical_profile_id(requested)
        for pid, record in self.manager.records.items():
            manifest = record['manifest']
            if not manifest.get('game_profiles') or requested and requested != pid:
                continue
            enabled = self.manager.enabled(pid, data)
            if query['state'] in ('enabled', 'disabled') and enabled != (query['state'] == 'enabled'):
                continue
            error = None
            try:
                metadata = read_profile_catalog(record)
                state = 'indexed' if metadata is not None else 'unindexed'
            except ProfileCatalogError:
                metadata, state = None, 'error'
                error = 'Game profile metadata is unavailable; check the plugin package.'
            if record.get('error') or record.get('shutdown_error'):
                state = 'error'
                error = 'Engine plugin is unavailable; check the server diagnostics.'
            if query['state'] == 'error' and state != 'error':
                continue
            for identity in manifest['game_profiles']:
                row = dict(profile_id=identity, plugin_id=pid, plugin_name=manifest['name'],
                           plugin_version=manifest['version'], enabled=enabled, catalog_state=state)
                if metadata is not None:
                    row.update(metadata[identity])
                row.update(release_metadata(row))
                if error:
                    row['error'] = error
                if needle and needle not in (' '.join(str(row.get(key, '')) for key in
                        ('profile_id', 'plugin_id', 'plugin_name', 'name', 'engine', 'edition', 'vndb_id'))
                        + ' ' + release_search_text(row)).casefold():
                    continue
                rows.append(row)
        rows.sort(key=lambda row: (row.get('name', row['profile_id']).casefold(), row['profile_id']))
        start = query['offset']
        return dict(success=True, items=rows[start:start + query['limit']], total=len(rows),
                    limit=query['limit'], offset=start)

    def _profile_record(self, identity):
        pid = identity.split(':', 1)[0]
        if pid not in self.manager.records:
            identity = canonical_profile_id(identity)
            pid = identity.split(':', 1)[0]
        record = self.manager.records.get(pid)
        if record is None or identity not in record['manifest'].get('game_profiles', []):
            raise ProjectError('not_found', 'Game profile not found')
        return identity, pid, record

    def profile(self, identity):
        from scriptneko.game_assets.contracts import GameAssetError, profile_to_dict
        from scriptneko.game_assets.catalog import profile_release_metadata
        from scriptneko.game_assets.workspace import profile_capabilities
        from scriptneko.adapters.folder_discovery import profile_kinds
        identity, pid, record = self._profile_record(identity)
        if not self.manager.enabled(pid):
            raise ProjectError('conflict', 'Enable the engine plugin before opening its game profile')
        if self.game_assets is None or self.formats is None:
            raise ProjectError('unavailable', 'Game profile registry unavailable')
        try:
            profile = self.game_assets.get_profile(identity)
            availability = profile_capabilities(profile, self.game_assets, self.formats)
        except GameAssetError:
            raise ProjectError('conflict', 'Game profile is unavailable; check its engine plugin') from None
        if not self.manager.enabled(pid):
            raise ProjectError('conflict', 'Engine plugin was disabled while reading the game profile')
        return dict(success=True, item=profile_to_dict(profile) | profile_release_metadata(record, identity, profile.version)
                    | {'plugin_id': pid, 'availability': availability, 'import_kinds': profile_kinds(profile)})

    def profile_source(self, identity):
        from scriptneko.adapters.profile_sharing import build_profile_package, source_notices
        from scriptneko.game_assets.catalog import profile_release_metadata
        from scriptneko.game_assets.profile_bundle import read_profile_bundle

        identity, pid, record = self._profile_record(identity)
        with self.manager.plugin_lock(pid):
            try:
                if 'game_profiles_file' in record['manifest']:
                    profiles = read_profile_bundle(record['path'], record['manifest'])
                    profile = next(item for item in profiles if item.profile_id == identity)
                else:
                    if not self.manager.enabled(pid):
                        raise ProjectError('conflict', 'Enable this profile provider before downloading its definition')
                    if self.game_assets is None:
                        raise ProjectError('unavailable', 'Game profile registry unavailable')
                    profile = self.game_assets.get_profile(identity)
                release = profile_release_metadata(record, identity, profile.version)
                notices = source_notices(record['path'])
                versions = {key: value['manifest']['version'] for key, value in self.manager.records.items()}
                result = build_profile_package(profile, record['manifest'], notices, release, versions)
                if 'game_profiles_file' not in record['manifest'] and not self.manager.enabled(pid):
                    raise ProjectError('conflict', 'Profile provider was disabled while preparing its definition')
                return result
            except ProjectError:
                raise
            except (ValueError, OSError, KeyError, TypeError, StopIteration):
                raise ProjectError('unavailable', 'Game profile source or notices are unavailable') from None

    def _candidate(self, resource):
        current = self.manager.config()
        entry = copy.deepcopy(self._plugin_entry(current, resource))
        plugins = {**current.get('PLUGINS', {}), resource: entry}
        return {**current, 'PLUGINS': plugins}, entry

    def prepare(self, resource, values):
        if resource == DEFAULT:
            pid = values['provider']
            if pid not in {p['id'] for p in self.manager.providers()}:
                raise ProjectError('invalid', 'Choose an enabled provider')
            self.manager.load(pid)
            return pid
        patch = self.manager.validate_settings(resource, values.get('settings', {}))
        candidate, entry = self._candidate(resource)
        if 'enabled' in values:
            entry['enabled'] = values['enabled']
        enabled = self.manager.enabled(resource, candidate)
        context = self.manager.load(resource) if enabled else self._record(resource)['context']
        # Loading may migrate persisted settings. Publication checks the revision
        # again and rejects the stale command instead of silently rebasing it.
        candidate, entry = self._candidate(resource)
        entry.setdefault('settings', {}).update(patch)
        if 'enabled' in values:
            entry['enabled'] = values['enabled']
        if context and context.settings_validator:
            try:
                with invocation_scope(None):
                    _invoke(context.settings_validator, self.manager.settings(resource, candidate), enabled)
            except PluginError:
                raise
            except Exception:
                LOG.error('plugin_settings_validator_failed [%s]', resource)
                raise ProjectError('invalid', 'Plugin could not validate its settings') from None
        return entry

    def prepare_activation(self, resources, profile):
        data = self.config.get_all()
        pending = {}
        for resource in resources:
            record = self._record(resource)
            manifest = record['manifest']
            if (record.get('installed') or manifest.get('settings_version')
                    or manifest.get('data_version') or manifest.get('settings')):
                raise ProjectError('plugin_unavailable', 'Automatic setup requires stateless bundled plugins')
            if self.manager.enabled(resource, data):
                continue
            # An administrator's explicit opt-out overrides folder detection.
            if self._plugin_entry(data, resource).get('enabled') is False:
                raise ProjectError('plugin_unavailable', 'Automatic activation is disabled for this plugin')
            pending[resource] = dict(revision=self._snapshot(data, resource)[0],
                                     operation_id=secrets.token_hex(16), values={'enabled': True})
        prepared = {pid: (command, self.prepare(pid, command['values'])) for pid, command in pending.items()}
        self._verify_activation(resources, profile)
        return prepared

    def _verify_activation(self, resources, profile):
        """Check all declared codecs without changing live permissions.

        The service holds the selected plugin locks. Use the actual prepared
        adapters in private registries so no other thread can discover, invoke
        or start a disabled provider while its configuration is being checked.
        """
        from scriptneko.formats import FormatError, FormatRegistry
        from scriptneko.game_assets.contracts import GameAssetError, profile_to_dict
        from scriptneko.game_assets.registry import GameAssetRegistry
        from scriptneko.game_assets.workspace import profile_capabilities
        from scriptneko.sdk import Invocation

        assets, formats = GameAssetRegistry(), FormatRegistry()
        try:
            for pid in resources:
                context = self.manager.load(pid)
                if context.startup or context.shutdown:
                    raise ProjectError('plugin_unavailable', 'Automatic setup requires stateless plugins')
                for codec in context.archive_codecs.values():
                    assets.register_archive_codec(codec)
                for codec in context.package_codecs.values():
                    assets.register_package_codec(codec)
                for codec in context.image_codecs.values():
                    assets.register_image_codec(codec)
                for adapter in context.formats.values():
                    formats.register(adapter)
            if profile.profile_id.startswith('vn_auto:'):
                from scriptneko.vn_auto.scan import validate_plan
                if tuple(resources) != validate_plan(profile):
                    raise ProjectError('plugin_unavailable', 'Detected engine changed during activation')
                registered = profile
            else:
                registered = context.game_profiles.get(profile.profile_id)
            if not registered or profile_to_dict(registered) != profile_to_dict(profile):
                raise ProjectError('plugin_unavailable', 'Bundled profile changed during activation')
            with invocation_scope(Invocation(surface='game_asset', readonly=True)):
                availability = profile_capabilities(registered, assets, formats)
            if not availability['read'] or not availability['write']:
                raise ProjectError('plugin_unavailable', 'Bundled profile requires complete editable support')
        except (GameAssetError, FormatError):
            raise ProjectError('plugin_unavailable', 'Bundled profile capabilities unavailable') from None

    def _receipt(self, data, updated, resource, actor, command):
        # The receipt is excluded from the revision, the fresh nonce is included.
        state = updated[STATE][resource] = dict(nonce=secrets.token_hex(32), receipt={})
        state['receipt'] = dict(actor=actor, operation_id=command['operation_id'],
            fingerprint=self._digest(data, [resource, actor, command]), revision='0' * 64)
        revision = self._snapshot(updated, resource)[0]
        state['receipt']['revision'] = revision
        return revision

    def publish_activation(self, actor, prepared):
        if not prepared:
            return
        with self.manager.lock, self.config.lock:
            data = self.config.get_all()
            patch = {key: copy.deepcopy(data.get(key, {})) for key in ('PLUGINS', STATE)}
            for resource, (command, entry) in prepared.items():
                self._check(data, resource, actor, command)
                patch['PLUGINS'][resource] = entry
                self._receipt(data, {**data, **patch}, resource, actor, command)
            if not self.config.update(patch):
                raise ProjectError('unavailable', 'Plugin settings save unavailable')

    def publish(self, resource, actor, command, prepared):
        with self.manager.lock, self.config.lock:
            data = self.config.get_all()
            replay = self._check(data, resource, actor, command)
            if not replay:
                if resource == DEFAULT:
                    if prepared not in {p['id'] for p in self.manager.providers(data)}:
                        raise ProjectError('conflict', 'Provider is no longer available')
                    patch = {'DEFAULT_TRANSLATION_PROVIDER': prepared}
                else:
                    plugins = copy.deepcopy(data.get('PLUGINS', {}))
                    plugins[resource] = prepared
                    patch = {'PLUGINS': plugins}
                states = copy.deepcopy(data.get(STATE, {}))
                revision = self._receipt(data, {**data, **patch, STATE: states}, resource, actor, command)
                if not self.config.update({**patch, STATE: states}):
                    raise ProjectError('unavailable', 'Plugin settings save unavailable; retry the same command')
            else:
                revision = self._snapshot(data, resource)[0]
            return dict(success=True, revision=revision, operation_id=command['operation_id'], replayed=replay)

    def finish(self, resource):
        if resource != DEFAULT and not self.manager.enabled(resource):
            return self.manager.shutdown(resource)
        return []
