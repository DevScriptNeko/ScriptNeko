"""Local trusted plugin registry. No Flask dependency and no automatic code downloads."""
import copy
import importlib.util
import json
import logging
from pathlib import Path
import sys
import threading
import traceback
import uuid
from contextlib import contextmanager
from dataclasses import replace

from scriptneko.plugin_layout import check_group_manifest, check_plugin_location, iter_plugin_manifests
from scriptneko.game_assets.profile_ids import canonical_profile_id, legacy_profile_id
from scriptneko.sdk import PluginContext, PluginError, TranslationResponse
from scriptneko.sdk.contracts import _callback, _invoke
from plugin_manifest import declared_file, read_manifest, validate_manifest, validate_values
from scriptneko.sdk import Invocation, Cancellation
from scriptneko.sdk._scope import invocation_scope, current
from scriptneko.adapters.plugin_state import PluginState
from scriptneko.sdk import ProjectTransferContext
from scriptneko.sdk.project_transfer import project_json, validate_project_extension

LOG = logging.getLogger(__name__)


def _settings_versions(manifest, entry):
    # JSON Schema accepts both 1 and 1.0 as an integer. Older migrations could
    # publish the latter, which must remain readable after a restart.
    target = int(manifest.get('settings_version', 0))
    version = entry.get('settings_version', 0)
    if type(version) is float and version.is_integer():
        version = int(version)
    if type(version) is not int or version < 0:
        raise PluginError('Invalid plugin settings version', code='version')
    if version > target:
        raise PluginError('Plugin settings require a newer plugin', code='version')
    return version, target


def lifecycle_call(callback, *args):
    # Setup/migrations/start/cleanup cannot borrow the caller's active actor.
    with invocation_scope(None):
        return _invoke(callback, *args)

def log_failure(message, pid, exc):
    # Useful frame locations without exception messages, locals, or source lines
    # that might contain API keys supplied by a third-party callback.
    frames = ' -> '.join(f'{f.filename}:{f.lineno} ({f.name})' for f in traceback.extract_tb(exc.__traceback__))
    LOG.error('%s [%s] %s at %s', message, pid, type(exc).__name__, frames)



class PluginManager:
    def __init__(self, root=None, config_getter=None, data_root=None):
        from scriptneko.resources import application_root
        self.root = Path(root or application_root() / 'plugins').resolve()
        self.config_getter = config_getter or (lambda: {})
        self.data_root = Path(data_root).resolve() if data_root is not None else None
        # Downloaded packages belong to this installation's writable data, not
        # the application's bundled code or another data profile's inventory.
        self.install_root = (self.data_root.parent / 'plugins').resolve() if self.data_root else self.root
        self.roots = tuple(dict.fromkeys((self.root, self.install_root)))
        self.state_boundary = PluginState.shared_boundary(self.data_root) if self.data_root else threading.RLock()
        self.records = {}
        self.discovery_errors = []
        self.lock = threading.RLock()
        self.server_port = lambda: None
        self.host_factory = lambda pid, grants, state: None
        self.namespace = "_scriptneko_plugins_" + uuid.uuid4().hex
        self.closing = False
        self.discover()

    def discover(self):
        for root in self.roots:
            for path in iter_plugin_manifests(root, grouped=root == self.root):
                self._discover_manifest(path, root)

    def _discover_manifest(self, path, root):
        try:
            if path.parent.parent != root:
                check_group_manifest(path)
            if not path.resolve().is_relative_to(root):
                raise ValueError('Manifest outside plugin directory')
            manifest = read_manifest(path)
            validate_manifest(manifest)
            if 'game_profiles_file' not in manifest:
                # Check the package before following any declared files and
                # recheck its location after the file probes. Data-only
                # manifests cannot declare an entrypoint or UI assets.
                check_plugin_location(root, path.parent, manifest)
                self._file(path.parent, manifest.get('entrypoint', 'plugin.py'))
                for assets in manifest.get('ui', {}).values():
                    for kind in ('js', 'css'):
                        for name in assets.get(kind, []):
                            self._file(path.parent, name)
            self._check_package_location_and_id(root, path.parent, manifest)
            self._publish_package_record(path.parent, manifest)
        except Exception as exc:
            self.discovery_errors.append({'directory': path.parent.relative_to(root).as_posix(), 'error': str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError) else 'Could not read plugin manifest'})

    def _check_package_location_and_id(self, root, path, manifest):
        pid = manifest['id']
        check_plugin_location(root, path, manifest)
        if canonical_profile_id(pid) in self.records or legacy_profile_id(pid) in self.records:
            raise ValueError('Mismatched or duplicate plugin ID')

    def add_package_record(self, path, manifest):
        """Publish validated declarations only; never imports package code."""
        parent = path.parent.resolve()
        self._check_package_location_and_id(parent if parent in self.roots else self.root, path, manifest)
        # Installation is independent of discovery. Validate the supplied
        # data-only manifest even when a preview already checked it.
        if 'game_profiles_file' in manifest:
            validate_manifest(manifest)
        self._publish_package_record(path, manifest)

    def _publish_package_record(self, path, manifest):
        pid = manifest['id']
        if 'game_profiles_file' in manifest:
            from scriptneko.game_assets.profile_bundle import read_profile_bundle
            if path.parent.parent == self.root / 'games':
                from scriptneko.game_assets.profile_bundle import validate_bundled_discovery
                validate_bundled_discovery(path, manifest)
            else:
                read_profile_bundle(path, manifest)
        # Discovery starts with canonical roots. Recheck a flat package's
        # parent before classifying it, so a moved installation directory
        # can never turn an installed package into a bundled one.
        parent = path.parent.resolve()
        if path.parent in self.roots and parent != path.parent:
            raise ValueError('Plugin root changed during registration')
        record = {'manifest': manifest, 'path': path, 'context': None, 'error': None,
                            'installed': self.data_root is not None and parent == self.install_root,
                            'lock': threading.RLock(), 'shutdown_error': None,
                            'active_calls': 0, 'shutdown_pending': False, 'started': False, 'activated': False,
                            'cancel': threading.Event(),
                            'state': PluginState(self.data_root / pid, boundary=self.state_boundary)
                            if self.data_root and 'game_profiles_file' not in manifest else None}
        # Readers may be iterating a catalog while an administrator installs a
        # new disabled package. Publish a new mapping instead of resizing it.
        self.records = {**self.records, pid: record}

    @staticmethod
    def _file(root, name):
        return declared_file(root, name)

    def config(self):
        value = self.config_getter()
        return value.get_all() if hasattr(value, 'get_all') else value

    def validate_settings(self, pid, values):
        return validate_values(self.records[pid]['manifest'].get('settings', {}), values)

    def enabled(self, pid, config=None):
        record = self.records.get(pid)
        if not record:
            return False
        default = False if record.get('installed') else record['manifest'].get('enabled_by_default', False)
        # Explicit new settings always win. Only inert bundled profiles may
        # inherit an enable bit saved under a previous provider identifier.
        bundled_profile = not record.get('installed') and 'game_profiles_file' in record['manifest']
        fallback = legacy_profile_id(pid) if bundled_profile else pid
        if config is None:
            live = self.config_getter()
            lookup = getattr(live, 'plugin_enabled', None)
            if callable(lookup):
                return lookup(pid, fallback=fallback, default=default) is True
            config = live.get_all() if hasattr(live, 'get_all') else live
        entries = config.get('PLUGINS', {})
        key = pid if pid in entries else fallback
        return entries.get(key, {}).get('enabled', default) is True

    def settings(self, pid, config=None):
        supplied_snapshot = config is not None
        config = self.config() if config is None else config
        schema = self.records[pid]['manifest'].get('settings', {})
        entry = config.get('PLUGINS', {}).get(pid, {})
        saved = entry.get('settings', {})
        version, target = _settings_versions(self.records[pid]['manifest'], entry)
        if version < target and self.enabled(pid) and self.enabled(pid, config):
            context = self.load(pid)
            if supplied_snapshot:
                # Historical snapshots are projected without mutating their
                # contents or publishing them over the live configuration.
                saved = lifecycle_call(context.settings_migration, version, copy.deepcopy(saved))
            else:
                # load() has already migrated and atomically published settings.
                # Do not invoke the callback twice for the first live read.
                entry = self.config().get('PLUGINS', {}).get(pid, {})
                if entry.get('settings_version', 0) != target:
                    raise PluginError('Plugin settings migration is incomplete', code='version')
                saved = entry.get('settings', {})
        saved = validate_values(schema, saved)
        result = {}
        for key, field in schema.items():
            if key in saved:
                value = saved[key]
            else:
                value = copy.deepcopy(field.get('default', [] if field['type'] == 'secret_list' else ''))
            result[key] = copy.deepcopy(value)
        return result

    def load(self, pid):
        with self.plugin_lock(pid):
            record = self.records.get(pid)
            if not record:
                raise PluginError(f'Unknown plugin: {pid}')
            if self.closing or record['shutdown_pending']:
                raise PluginError(f'Plugin {pid} is stopping; wait for active calls to finish')
            if record['shutdown_error']:
                raise PluginError(record['shutdown_error'])
            if record['error']:
                raise PluginError(record['error'])
            if record['context'] is not None:
                return record['context']
            context = None
            dependency_error = None
            module_name = self.namespace + '_' + pid
            try:
                manifest = record['manifest']
                if 'game_profiles_file' in manifest:
                    # A data package never imports an entrypoint, requests host
                    # services or initializes a plugin state database.
                    from scriptneko.game_assets.profile_bundle import read_profile_bundle
                    validate_manifest(manifest)
                    profiles = read_profile_bundle(record['path'], manifest)
                    context = PluginContext(pid)
                    for profile in profiles:
                        context.register_game_profile(profile)
                    record['context'] = context
                    record['started'] = True
                    record['cancel'].clear()
                    return context
                from importlib.metadata import version, PackageNotFoundError
                for dependency, required in manifest.get('dependencies', {}).items():
                    try:
                        installed = version(dependency)
                    except PackageNotFoundError:
                        installed = None
                    if installed != required:
                        dependency_error = f'Plugin {pid} requires {dependency}=={required}; install declared dependencies in the application environment.'
                        raise ValueError('Missing or incompatible dependency')
                path = self._file(record['path'], manifest.get('entrypoint', 'plugin.py'))
                spec = importlib.util.spec_from_file_location(module_name, path, submodule_search_locations=[str(record['path'])])
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)
                context = PluginContext(pid, self.data_root / pid if self.data_root else None,
                                        host=self.host_factory(pid, manifest.get('services', []), record['state']))
                lifecycle_call(_callback(module.setup), context)
                if context.output_token_limit and tuple(map(int, manifest.get('min_sdk', '2.0.0').split('.'))) < (2, 6, 0):
                    raise ValueError('Host-enforced output token budgets require min_sdk 2.6.0')
                if context.image_input is not None and tuple(map(int, manifest.get('min_sdk','2.0.0').split('.'))) < (2,7,0):
                    raise ValueError('Bounded image input requires min_sdk 2.7.0')
                if context.project_transfer and tuple(map(int, manifest.get('min_sdk', '2.0.0').split('.'))) < (2, 5, 0):
                    raise ValueError('Portable project content requires min_sdk 2.5.0')
                adapters = (*context.formats.values(), *context.archive_codecs.values(), *context.package_codecs.values(), *context.image_codecs.values())
                from scriptneko.sdk import GamePackage
                if ((context.package_codecs or any(type(source) is GamePackage for profile in context.game_profiles.values() for source in profile.sources))
                        and tuple(map(int, manifest.get('min_sdk', '2.0.0').split('.'))) < (2, 16, 0)):
                    raise ValueError('Native package codecs and profiles require min_sdk 2.16.0')
                if (any(rule.excludes for profile in context.game_profiles.values() for source in profile.sources for rule in source.rules)
                        and tuple(map(int, manifest.get('min_sdk', '2.0.0').split('.'))) < (2, 14, 0)):
                    raise ValueError('Native game asset rule exclusions require min_sdk 2.14.0')
                if (any(profile.vndb_id is not None for profile in context.game_profiles.values())
                        and tuple(map(int, manifest.get('min_sdk', '2.0.0').split('.'))) < (2, 20, 0)):
                    raise ValueError('Canonical VNDB game profile IDs require min_sdk 2.20.0')
                from scriptneko.game_assets.profile_bundle import validate_profile_sdk
                validate_profile_sdk(context.game_profiles.values(), manifest.get('min_sdk', '2.0.0'))
                if (any(getattr(adapter, 'validate_config', None) is not None for adapter in adapters)
                        and tuple(map(int, manifest.get('min_sdk', '2.0.0').split('.'))) < (2, 10, 0)):
                    raise ValueError('Native configuration preflight requires min_sdk 2.10.0')
                caps = manifest.get('capabilities', [])
                if bool(context.provider) != ('translation' in caps):
                    raise ValueError('Translation capability does not match setup')
                if (context.image_input is not None) != ('vision' in caps):
                    raise ValueError('Vision capability does not match provider registration')
                if (context.image_editor is not None) != ('image_edit' in caps):
                    raise ValueError('Image editing capability does not match registration')
                if context.image_editor is not None:
                    if tuple(map(int,manifest.get('min_sdk','2.0.0').split('.'))) < (2,8,0):
                        raise ValueError('Image editing requires min_sdk 2.8.0')
                    field=manifest.get('settings',{}).get(context.image_edit_model_setting,{})
                    if field.get('type') != 'string':
                        raise ValueError('Image editor requires a declared string model setting')
                if context.hooks and 'hooks' not in caps:
                    raise ValueError('Undeclared hooks capability')
                if bool(context.challenge) != ('auth_challenge' in caps):
                    raise ValueError('Challenge capability does not match setup')
                declared = {a['id'] for a in manifest.get('actions', [])}
                if set(context.actions) != declared or (declared and 'actions' not in caps):
                    raise ValueError('Action declarations do not match setup')
                if set(context.formats) != set(manifest.get('formats', [])):
                    raise ValueError('Format declarations do not match setup')
                for capability in ('archive_codecs', 'package_codecs', 'image_codecs', 'game_profiles'):
                    if set(getattr(context, capability)) != set(manifest.get(capability, [])):
                        raise ValueError('Game asset declarations do not match setup')
                saved = copy.deepcopy(self.config().get('PLUGINS', {}).get(pid, {}))
                old_version, target = _settings_versions(manifest, saved)
                migrated = None
                if old_version < target:
                    if not context.settings_migration:
                        raise ValueError('Settings migration missing')
                    migrated = validate_values(manifest.get('settings', {}),
                        lifecycle_call(context.settings_migration, old_version, copy.deepcopy(saved.get('settings', {}))))
                if record['state'] is not None:
                    lifecycle_call(record['state'].initialize, manifest.get('data_version', 0), context.data_migration)
                elif manifest.get('data_version', 0):
                    raise ValueError('Versioned plugin state requires a data directory')
                if migrated is not None:
                    with self.lock:
                        plugins = copy.deepcopy(self.config().get('PLUGINS', {}))
                        entry = plugins.setdefault(pid, {})
                        entry.update(settings=migrated, settings_version=target)
                        config = self.config_getter()
                        result = config.update({'PLUGINS': plugins})
                        if result is False:
                            raise ValueError('Could not persist migrated settings')
                record['context'] = context
                record['started'] = True
                record['cancel'].clear()
                return context
            except Exception as exc:
                if context and context.shutdown:
                    try:
                        lifecycle_call(context.shutdown)
                    except Exception as cleanup_error:
                        log_failure('Setup rollback failed', pid, cleanup_error)
                for name in list(sys.modules):
                    if name == module_name or name.startswith(module_name + '.'):
                        sys.modules.pop(name, None)
                # Do not echo arbitrary exception text, which can contain provider secrets.
                record['error'] = dependency_error or f'Plugin {pid} could not initialize; check server log and restart after fixing it.'
                log_failure('Plugin initialization failed', pid, exc)
                raise PluginError(record['error']) from None

    def providers(self, config=None):
        return [copy.deepcopy(r['manifest']) for pid, r in self.records.items()
                if 'translation' in r['manifest'].get('capabilities', []) and self.enabled(pid, config) and not r['error']]

    def default_provider(self, config=None):
        config = self.config() if config is None else config
        configured = config.get('DEFAULT_TRANSLATION_PROVIDER')
        if configured:
            return configured
        providers = sorted(self.providers(config), key=lambda m: (m.get('priority', 100), m['id']))
        return providers[0]['id'] if providers else ''

    def image_editors(self, config=None):
        return [copy.deepcopy(record['manifest']) for pid,record in self.records.items()
                if 'image_edit' in record['manifest'].get('capabilities',[])
                and self.enabled(pid,config) and not record['error']]

    def edit_image(self,pid,request,config=None):
        from scriptneko.sdk import ImageEditCapability,ImageEditRequest,ImageEditResponse
        from scriptneko.adapters.editable_images import verify_editable_image
        if type(request) is not ImageEditRequest or not self.enabled(pid) or not self.enabled(pid,config):
            raise PluginError('Image editor is unavailable',code='disabled')
        with self.operation(pid,config,invocation=Invocation(project_id=request.project_id,
                actor_id=request.actor_id,request_id=request.batch_id,surface=request.surface,readonly=True)) as context:
            if context.image_editor is None:
                raise PluginError('This plugin cannot edit images',code='image_unsupported')
            try:
                capability=_invoke(context.image_edit_capability,request.model)
            except Exception:
                raise PluginError('Image editor capability lookup failed',code='input') from None
            if type(capability) is not ImageEditCapability:
                raise PluginError('Selected model does not support image editing',code='image_unsupported')
            image=request.image
            if (len(image.data)>capability.max_bytes or max(image.width,image.height)>capability.max_edge
                    or image.width*image.height>capability.max_pixels):
                raise PluginError('Image exceeds selected editor limits',code='input')
            verify_editable_image(image)
            settings=self.settings(pid,config)
            if settings.get(context.image_edit_model_setting)!=request.model:
                raise PluginError('Image editor model changed',code='provider_changed')
            _invoke(context.image_edit_settings_validator,settings)
            try:
                result=_invoke(context.image_editor,request,settings)
            except PluginError:
                raise
            except Exception as error:
                log_failure('Image edit failed',pid,error)
                raise PluginError('Image editor outcome is uncertain',code='uncertain',uncertain=True) from None
            if type(result) is not ImageEditResponse:
                raise PluginError('Image editor returned invalid output',code='response_invalid',uncertain=True)
            verify_editable_image(result.image)
            output=result.image
            if (len(output.data)>capability.max_bytes or max(output.width,output.height)>capability.max_edge
                    or output.width*output.height>capability.max_pixels):
                raise PluginError('Image editor output exceeds its declared limits',code='response_invalid',uncertain=True)
            return result

    def generate(self, pid, request, config=None):
        if not self.enabled(pid) or not self.enabled(pid, config):
            raise PluginError(f'Provider {pid or "(none)"} is missing or disabled. Select an enabled plugin.')
        with self.operation(pid, config, invocation=Invocation(project_id=request.project_id, actor_id=request.actor_id, request_id=request.batch_id,
                            surface=request.surface)) as context:
            if not context.provider:
                raise PluginError(f'Plugin {pid} is not a translation provider')
            if request.max_output_tokens is not None and not context.output_token_limit:
                raise PluginError('This provider cannot enforce the requested output token budget', code='budget_unsupported')
            settings = self.settings(pid,config)
            if request.images:
                from scriptneko.sdk import ImageInputCapability
                try:
                    capability = _invoke(context.image_input,settings.get('model','')) if context.image_input else None
                except Exception:
                    raise PluginError('Provider image capability lookup failed',code='input') from None
                if type(capability) is not ImageInputCapability or request.max_output_tokens is None:
                    raise PluginError('Selected model does not support bounded image input',code='image_unsupported')
                if len(request.images)>capability.max_images or any(len(image.data)>capability.max_bytes or max(image.width,image.height)>capability.max_edge for image in request.images):
                    raise PluginError('Image exceeds selected model limits',code='input')
                from scriptneko.adapters.provider_images import verify_provider_image
                for image in request.images:
                    verify_provider_image(image)
            try:
                response = _invoke(context.provider, request, settings)
            except PluginError:
                raise
            except Exception as exc:
                log_failure('Provider call failed', pid, exc)
                raise PluginError(f'Plugin {pid} failed to generate a response') from None
        if not isinstance(response, TranslationResponse) or not isinstance(response.text, str) or not response.text.strip():
            raise PluginError(f'Plugin {pid} returned an empty or invalid response', retryable=True)
        if type(response.tokens) is not int or response.tokens < 0:
            raise PluginError(f'Plugin {pid} returned invalid token usage')
        return response

    def plugin_lock(self, pid):
        record = self.records.get(pid)
        if not record:
            raise PluginError(f'Unknown plugin: {pid}')
        return record['lock']

    @contextmanager
    def project_transfer_boundary(self):
        """Host holds its core write boundary before this installation state gate.

        Capture core, project files and extensions while both boundaries are
        held, and release before compression. This also blocks native state
        updates/migrations by every manager using this installation data root.
        """
        with self.state_boundary:
            yield

    @staticmethod
    def _transfer_call(pid, callback, *args):
        try:
            return lifecycle_call(callback, *args)
        except Exception as exc:
            log_failure('Portable project callback failed', pid, exc)
            raise PluginError('Plugin ' + pid + ' rejected portable project content', code='portable_extension_invalid') from None

    def project_extensions(self, project_id, context=None, *, retained_plugin_ids=()):
        """Export explicitly selected project content, without loading plugins.

        A nonempty project scope without a handler is an explicit error. Raw
        native state is never silently copied to pretend the export is complete.
        An inert retained envelope takes precedence over an empty native scope
        until the administrator explicitly activates that imported content.
        """
        context = context or ProjectTransferContext(project_id)
        if not isinstance(context, ProjectTransferContext) or context.source_project_id != project_id:
            raise PluginError('Invalid portable project export context', code='portable_extension_invalid')
        with self.project_transfer_boundary():
            states = {pid: record['state'] for pid, record in self.records.items()}
            if self.data_root and self.data_root.is_dir():
                for directory in self.data_root.iterdir():
                    if directory.is_dir() and directory.resolve().is_relative_to(self.data_root) and (directory / 'state.sqlite3').is_file():
                        states.setdefault(directory.name, PluginState(directory, boundary=self.state_boundary))
            extensions = []
            for pid, state in sorted(states.items()):
                snapshot = state.project_snapshot(project_id) if state else None
                native = snapshot['data'] if snapshot else {}
                if pid in retained_plugin_ids and not native:
                    continue
                record = self.records.get(pid)
                registration = record['context'].project_transfer if record and record['context'] else None
                if registration is None:
                    if native:
                        raise PluginError('Plugin ' + pid + ' has project content without a portable transfer handler', code='portable_content_unhandled')
                    continue
                manifest = record['manifest']
                transfer_context = replace(context, source_plugin_version=manifest['version'], target_plugin_version='')
                data = project_json(self._transfer_call(pid, registration.export, project_json(native), transfer_context))
                result = self._transfer_call(pid, registration.validate, registration.data_version, project_json(data), transfer_context)
                if result is not None:
                    raise PluginError('Portable extension validators must return None', code='portable_extension_invalid')
                extensions.append(validate_project_extension({'plugin_id': pid, 'plugin_version': manifest['version'],
                    'data_version': registration.data_version, 'data': data}))
            return extensions

    def prepare_project_extensions(self, extensions, context):
        """Build pure native-state plans; never load code or publish a state scope.

        Missing/disabled/unloaded plugins and newer portable versions remain
        inactive host-owned envelopes. The host can explicitly retry validation
        after the administrator has loaded a matching trusted installed plugin.
        """
        if not isinstance(context, ProjectTransferContext) or not context.target_project_id:
            raise PluginError('A destination project transfer context is required', code='portable_extension_invalid')
        if not isinstance(extensions, (list, tuple)) or len(extensions) > 256:
            raise PluginError('Invalid portable extension list', code='portable_extension_invalid')
        plans, seen = [], set()
        for raw in extensions:
            envelope = validate_project_extension(raw)
            pid = envelope['plugin_id']
            if pid in seen:
                raise PluginError('Duplicate portable extension plugin ID', code='portable_extension_invalid')
            seen.add(pid)
            record = self.records.get(pid)
            registration = record['context'].project_transfer if record and record['context'] else None
            reason = None
            if record is None:
                reason = 'plugin_missing'
            elif not self.enabled(pid):
                reason = 'plugin_disabled'
            elif registration is None or record['state'] is None or record['error']:
                reason = 'plugin_handler_unavailable'
            elif envelope['data_version'] > registration.data_version:
                reason = 'plugin_data_version_newer'
            if reason:
                plans.append({'envelope': envelope, 'state': None, 'status': 'inactive',
                              'warnings': [{'code': reason, 'plugin_id': pid}]})
                continue
            transfer_context = replace(context, source_plugin_version=envelope['plugin_version'], target_plugin_version=record['manifest']['version'])
            result = self._transfer_call(pid, registration.validate, envelope['data_version'], project_json(envelope['data']), transfer_context)
            if result is not None:
                raise PluginError('Portable extension validators must return None', code='portable_extension_invalid')
            native = project_json(self._transfer_call(pid, registration.import_data,
                envelope['data_version'], project_json(envelope['data']), transfer_context))
            native = project_json(self._transfer_call(pid, registration.remap, native, transfer_context))
            plans.append({'envelope': envelope, 'state': native, 'status': 'ready', 'warnings': [],
                          'target_plugin_version': record['manifest']['version'],
                          'target_data_version': record['manifest'].get('data_version', 0)})
        return plans

    def publish_project_extensions(self, plans, project_id):
        """Publish host-persisted plans after core commit, with replay-safe CAS.

        Return plugin IDs whose exact state is present. Unavailable plugins stay
        pending in the host. No setup, import callback, startup or observer runs.
        """
        published = []
        with self.project_transfer_boundary():
            for plan in plans:
                if plan.get('status') != 'ready':
                    continue
                envelope = validate_project_extension(plan['envelope'])
                pid = envelope['plugin_id']
                record = self.records.get(pid)
                if not record or record['state'] is None or not self.enabled(pid):
                    continue
                # A durable plan prepared by another code version must be
                # revalidated explicitly; never write incompatible native state.
                if record['manifest']['version'] != plan.get('target_plugin_version') or record['manifest'].get('data_version', 0) != plan.get('target_data_version'):
                    continue
                record['state'].publish_project(project_id, project_json(plan['state']), version=plan['target_data_version'])
                published.append(pid)
        return published

    @contextmanager
    def operation(self, pid, config=None, *, invocation=None):
        """Admit parallel provider/hook calls; never free their resources early."""
        record = self.records.get(pid)
        with self.plugin_lock(pid):
            if not self.enabled(pid) or (config is not None and not self.enabled(pid, config)):
                raise PluginError(f'Plugin {pid} is missing or disabled')
            context = self.load(pid)
            if not record['activated']:
                record['started'] = True  # Cleanup owns even a partially failed restart.
                try:
                    if context.startup:
                        lifecycle_call(context.startup)
                except Exception as exc:
                    log_failure('Plugin startup failed', pid, exc)
                    self._cleanup(pid, record)
                    record['error'] = f'Plugin {pid} could not start; restart after fixing it.'
                    raise PluginError(record['error']) from None
                record['started'] = record['activated'] = True
                record['cancel'].clear()
            record['active_calls'] += 1
        try:
            from dataclasses import replace
            invocation = invocation or Invocation(surface='callback')
            parent = current.get()
            own_cancellation = invocation.cancellation
            invocation = replace(invocation, cancellation=Cancellation(lambda:
                record['cancel'].is_set() or own_cancellation.requested or bool(parent and parent.cancellation.requested)))
            with invocation_scope(invocation):
                invocation.cancellation.check()
                yield context
        finally:
            with record['lock']:
                record['active_calls'] -= 1
                if record['active_calls'] == 0 and record['shutdown_pending']:
                    self._cleanup(pid, record)

    def emit(self, event, payload, config=None):
        """Each observer is isolated; before-hook failures veto the operation."""
        if event not in {'translation.before', 'translation.after', 'editor.before_save', 'editor.after_save'}:
            raise ValueError('Unknown plugin event')
        before = event in {'translation.before', 'editor.before_save'}
        for pid, record in self.records.items():
            if not self.enabled(pid) or not self.enabled(pid, config) or 'hooks' not in record['manifest'].get('capabilities', []):
                continue
            try:
                with self.operation(pid, config, invocation=self.event_scope(event, payload)) as context:
                    for callback in context.hooks.get(event, []):
                        try:
                            _invoke(callback, self.hook_payload(payload), self.settings(pid, config))
                        except PluginError as exc:
                            if before:
                                raise
                            log_failure('Plugin observer failed: ' + event, pid, exc)
                        except Exception as exc:
                            log_failure('Plugin hook failed: ' + event, pid, exc)
                            if before:
                                raise PluginError(f'Plugin {pid} failed to validate this operation') from None
            except PluginError:
                if before:
                    raise
                continue

    def event_receivers(self, event):
        """Durable after-save receivers; failures must reach the dispatcher.

        Stable names and event_id let extensions deduplicate external effects.
        Disabled plugins retain their pending deliveries until re-enabled.
        """
        receivers = {}
        for pid, record in self.records.items():
            if not self.enabled(pid) or 'hooks' not in record['manifest'].get('capabilities', []):
                continue
            def receive(payload, pid=pid):
                with self.operation(pid, invocation=self.event_scope(event, payload)) as context:
                    for callback in context.hooks.get(event, []):
                        _invoke(callback, self.hook_payload(payload), self.settings(pid))
            receivers['plugin:' + pid + ':' + event] = receive
        return receivers

    @staticmethod
    def hook_payload(payload):
        """Keep storage columns private; every callback receives its own projection."""
        from scriptneko.adapters.plugin_views import entry_view
        result = copy.deepcopy(payload)
        if 'entry' in result:
            result['entry'] = entry_view(result['entry'])
        return result

    @staticmethod
    def event_scope(event, payload):
        return Invocation(project_id=payload.get('project_id'), actor_id=payload.get('user_id'),
            request_id=payload.get('event_id') or payload.get('operation_id') or payload.get('batch_id') or uuid.uuid4().hex,
            surface=event, readonly=event.endswith('before') or event.endswith('before_save'))

    def register_formats(self, registry, *, plugin_id=None):
        from scriptneko.adapters.plugin_formats import PluginFormat
        for pid, record in self.records.items():
            if plugin_id is not None and pid != plugin_id:
                continue
            for identity in record['manifest'].get('formats', []):
                registry.register(PluginFormat(self, pid, identity))

    def register_game_assets(self, registry, *, plugin_id=None):
        """Install lazy codec/profile entries; disabled plugins never execute."""
        from scriptneko.game_assets.plugins import PluginCodec, PluginPackageCodec, profile_loader
        for pid, record in self.records.items():
            if plugin_id is not None and pid != plugin_id:
                continue
            for capability, kind in (('archive_codecs', 'archive'), ('package_codecs', 'package'), ('image_codecs', 'image')):
                for identity in record['manifest'].get(capability, []):
                    proxy = (PluginPackageCodec(self, pid, identity) if kind == 'package'
                             else PluginCodec(self, pid, identity, kind))
                    registry.register_lazy_codec(proxy, kind)
            for identity in record['manifest'].get('game_profiles', []):
                registry.register_lazy_profile(identity, profile_loader(self, pid, identity))

    def _cleanup(self, pid, record):
        """Caller owns the per-plugin lock; cleanup failure is never a veto."""
        record['shutdown_pending'] = False
        try:
            context = record['context']
            if context and context.shutdown and record['started']:
                lifecycle_call(context.shutdown)
            record['started'] = record['activated'] = False
            record['shutdown_error'] = None
        except Exception as exc:
            log_failure('Plugin cleanup failed', pid, exc)
            record['shutdown_error'] = f'Plugin {pid} could not release its resources. Check the server log.'

    def shutdown(self, pid=None):
        failures = []
        if pid is None:
            self.closing = True
        for key, record in self.records.items():
            if pid is not None and key != pid:
                continue
            with record['lock']:
                record['cancel'].set()
                if record['active_calls']:
                    record['shutdown_pending'] = True
                    failures.append(f'Plugin {key}: cleanup will run after active calls finish')
                else:
                    self._cleanup(key, record)
                    if record['shutdown_error']:
                        failures.append(record['shutdown_error'])
        return failures

    def challenge_html(self):
        from markupsafe import Markup
        parts = []
        for pid, record in self.records.items():
            if self.enabled(pid) and 'auth_challenge' in record['manifest'].get('capabilities', []):
                try:
                    with self.operation(pid) as context:
                        html = _invoke(context.challenge[0], self.settings(pid))
                        if not isinstance(html, str):
                            raise TypeError('Challenge renderer must return HTML text')
                        parts.append(html)
                except Exception as exc:
                    log_failure('Security challenge rendering failed', pid, exc)
                    # A broken security plugin must not silently remove protection.
                    parts.append('<p role="alert">Security challenge unavailable. Contact the administrator.</p>')
        return Markup(''.join(parts))

    def verify_challenges(self, tokens, remote_ip):
        if not isinstance(tokens, dict):
            return False
        for pid, record in self.records.items():
            if self.enabled(pid) and 'auth_challenge' in record['manifest'].get('capabilities', []):
                try:
                    with self.operation(pid) as context:
                        if _invoke(context.challenge[1], tokens.get(pid, ''), remote_ip, self.settings(pid)) is not True:
                            return False
                except Exception as exc:
                    log_failure('Security challenge verification failed', pid, exc)
                    return False
        return True
