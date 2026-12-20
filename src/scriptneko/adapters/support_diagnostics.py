"""Allowlisted support evidence, local checks and synthetic provider diagnostics."""
from collections import deque
from contextlib import closing
from copy import deepcopy
from importlib.metadata import PackageNotFoundError, version
from io import BytesIO
import json
import logging
from pathlib import Path
import platform
import re
import socket
import sqlite3
from threading import Lock
import time
from tempfile import TemporaryFile
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from scriptneko.domain.translation import build_request, parse_response
from scriptneko.languages import DEFAULT_PROJECT_PROMPT, DEFAULT_TECHNICAL_PROMPT
from scriptneko.sdk import PluginError, Invocation, Cancellation
from scriptneko.sdk._scope import invocation_scope
from scriptneko.services.projects import ProjectError
from scriptneko.services.accounts import AccountError
from .diagnostics import report as passive_report
from .persistence.migrations import MIGRATIONS

MAX_BUNDLE = 2 * 1024 * 1024
DEPENDENCIES = ('mcp', 'a2wsgi', 'Pillow', 'olefile', 'google-genai')
ERROR_CODES = frozenset({'supervisor_error', 'global_settings_unavailable', 'chat_delivery_failed',
    'attachment_cleanup_failed', 'project_export_failed', 'plugin_action_failed', 'translation_diagnostics_unavailable',
    'ai_team_worker_error', 'ai_assistant_worker_error', 'graphic_image_edit_worker_error'})
SAFE_TOKEN = re.compile(r'^[A-Za-z0-9_.+-]{1,100}$')
MASKS = (
    re.compile(r'\b(?:sk|api|token|secret)[-_][A-Za-z0-9_-]{8,}\b', re.I),
    re.compile(r'\bBearer\s+\S+', re.I),
    re.compile(r'[A-Za-z]:[\\/][^\s"<>]+'),
    re.compile(r'\\\\[^\s"<>]+'),
    re.compile(r'(?<![A-Za-z0-9])(?:\d{1,3}\.){3}\d{1,3}(?![A-Za-z0-9])'),
    re.compile(r'\b[A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'),
)


class DiagnosticCodes(logging.Handler):
    """Retain fixed event identifiers only, never arbitrary log payloads."""
    def __init__(self, clock=time.time):
        super().__init__(logging.ERROR)
        self.clock, self.events, self.guard = clock, deque(maxlen=50), Lock()

    def emit(self, record):
        try:
            message = record.getMessage()
            if len(message) > 4096:
                return
            event = message if message in ERROR_CODES else json.loads(message).get('event')
            if event in ERROR_CODES:
                with self.guard:
                    self.events.append({'code': event, 'at': int(self.clock())})
        except (ValueError, TypeError, AttributeError):
            return

    def snapshot(self):
        with self.guard:
            return [dict(row) for row in self.events if self.clock() - row['at'] < 3600]


def _safe(value):
    return value if isinstance(value, str) and SAFE_TOKEN.fullmatch(value) else 'unavailable'


def _known_secrets(config, manager):
    secrets = set()
    def add(value):
        if isinstance(value, str) and len(value) >= 4:
            secrets.add(value)
        elif isinstance(value, (list, tuple)):
            for item in value:
                add(item)
    for key, value in config.items():
        if re.search(r'(secret|password|token|api.?key|credential|cookie)', key, re.I):
            add(value)
    for pid, record in manager.records.items():
        definitions = record.get('manifest', {}).get('settings', {})
        entry = config.get('PLUGINS', {}).get(pid, {})
        settings = entry.get('settings', {}) if isinstance(entry, dict) else {}
        if not isinstance(settings, dict):
            settings = {}
        for key, definition in definitions.items():
            if definition.get('type') in {'secret', 'secret_list'}:
                add(settings.get(key))
    return sorted(secrets, key=len, reverse=True)


def redact(value, secrets=()):
    """Defence in depth after allowlisting; never a raw-log export mechanism."""
    if isinstance(value, dict):
        return {str(key): redact(item, secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item, secrets) for item in value]
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, '[redacted]')
        for pattern in MASKS:
            value = pattern.sub('[redacted]', value)
        return value[:1000]
    return value


class SupportChecks:
    def __init__(self, runtime):
        self.runtime = runtime
        self.codes = DiagnosticCodes()
        runtime.error_logger.addHandler(self.codes)

    def close(self):
        self.runtime.error_logger.removeHandler(self.codes)
        self.codes.close()

    def providers(self):
        config = self.runtime.config.get_all()
        return [{'id': manifest['id'], 'name': manifest['name']} for manifest in self.runtime.plugins.providers(config)]

    def check_provider(self, provider):
        if provider not in {item['id'] for item in self.providers()}:
            raise ProjectError('invalid', 'Select an enabled translation provider')

    def _database(self):
        database = self.runtime.paths.database
        if not database.is_file() or database.is_symlink():
            return {'status': 'failed', 'code': 'database_missing'}
        deadline = time.monotonic() + 3
        try:
            with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)) as conn:
                conn.execute('PRAGMA query_only=ON')
                conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
                applied = conn.execute('SELECT version,name FROM schema_migrations ORDER BY version').fetchall()
                expected = [(migration.version, migration.name) for migration in MIGRATIONS]
                ledger = 'passed' if applied == expected else 'failed'
                integrity = 'passed' if conn.execute('PRAGMA quick_check(1)').fetchone() == ('ok',) else 'failed'
                foreign_keys = 'passed' if conn.execute('PRAGMA foreign_key_check').fetchone() is None else 'failed'
                return dict(status='passed' if {ledger, integrity, foreign_keys} == {'passed'} else 'failed',
                    code='database_checked', schema_version=len(applied),
                    migration_ledger=ledger, quick_check=integrity, foreign_keys=foreign_keys)
        except sqlite3.Error:
            return {'status': 'failed', 'code': 'database_unavailable'}

    def _graphics(self):
        """Aggregate storage counters only; never names, comments or image bytes."""
        try:
            with closing(sqlite3.connect(self.runtime.paths.database.as_uri()+'?mode=ro',uri=True,timeout=1)) as conn:
                conn.execute('PRAGMA query_only=ON')
                deadline=time.monotonic()+3
                conn.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
                conn.execute('BEGIN')
                return dict(status='passed',assets=conn.execute('SELECT count(*) FROM project_graphics').fetchone()[0],
                    versions=conn.execute('SELECT count(*) FROM project_graphic_versions').fetchone()[0],
                    retained_bytes=conn.execute('SELECT COALESCE(sum(size),0) FROM project_graphic_blobs').fetchone()[0],
                    enabled_projects=conn.execute("SELECT count(*) FROM projects WHERE metadata IS NOT NULL AND json_extract(metadata,'$.allow_graphics')=1").fetchone()[0])
        except sqlite3.Error:
            return dict(status='failed',assets=0,versions=0,retained_bytes=0,enabled_projects=0)

    def _writable(self):
        # Do not probe each project, overwrite files, or follow redirected dirs.
        root = self.runtime.paths.root.resolve()
        directory = root / '.support-diagnostics'
        try:
            if directory.is_symlink() or (hasattr(directory, 'is_junction') and directory.is_junction()):
                return {'status': 'failed', 'code': 'diagnostic_path_redirected'}
            directory.mkdir(exist_ok=True)
            if directory.resolve().parent != root:
                return {'status': 'failed', 'code': 'diagnostic_path_redirected'}
            with TemporaryFile(dir=directory) as stream:
                stream.write(b'ScriptNeko diagnostic write check\n')
                stream.flush()
            return {'status': 'passed', 'code': 'diagnostic_directory_writable'}
        except OSError:
            return {'status': 'failed', 'code': 'diagnostic_directory_unavailable'}

    def _local_port(self):
        host = '::1' if self.runtime.settings.host == '::1' else '127.0.0.1'
        start = time.monotonic()
        try:
            with socket.create_connection((host, self.runtime.settings.port), timeout=2):
                return dict(status='passed', code='loopback_port_reachable',
                            latency_ms=round((time.monotonic() - start) * 1000))
        except OSError:
            return {'status': 'failed', 'code': 'loopback_port_unreachable'}

    def _translation(self, provider, actor, authorize):
        self.check_provider(provider)
        runtime = self.runtime
        config = deepcopy(runtime.config.get_all())
        # Never send the user's global/project prompt, context, or any game text.
        config.update(TIMEOUT_SECONDS=30, MAX_RETRIES=0, technical_prompt=DEFAULT_TECHNICAL_PROMPT,
                      default_project_prompt=DEFAULT_PROJECT_PROMPT)
        context = dict(source_locale='en', target_locale='pl', prompt_mode='default', prompt='',
                       story_context='', glossary=[], characters=[])
        batch = [('diagnostic_line', 'N', 'Hello.', None)]
        request = build_request(batch, config, 'SUPPORT_DIAGNOSTIC', uuid4().hex, context,
            project_id=None, surface='support_diagnostics', actor_id=actor)
        start = time.monotonic()
        try:
            authorize()
            self.check_provider(provider)
            if runtime.closing.is_set():
                raise PluginError('Diagnostic cancelled during shutdown', code='cancelled')
            def cancelled():
                if runtime.closing.is_set():
                    return True
                try:
                    authorize()
                    return False
                except AccountError:
                    return True
            with invocation_scope(Invocation(actor_id=actor, surface='support_diagnostics', readonly=True,
                    cancellation=Cancellation(cancelled))):
                response = runtime.plugins.generate(provider, request, config)
            if len(response.text.encode('utf-8')) > 65536:
                raise PluginError('Diagnostic response exceeded its boundary', code='response_too_large')
            try:
                parse_response(response.text, batch)
            except PluginError:
                raise PluginError('Diagnostic response format did not match the contract', code='response_format_invalid') from None
            return dict(status='passed', code='translation_contract_passed',
                        provider=_safe(provider), latency_ms=round((time.monotonic() - start) * 1000),
                        reported_tokens=min(response.tokens, 1000000000), usage_known=response.tokens > 0)
        except PluginError as error:
            code = error.code if type(error.code) is str and error.code in {'cancelled', 'timeout', 'authentication', 'rate_limit', 'invalid', 'provider_changed', 'configuration', 'response_too_large', 'response_format_invalid'} else 'provider_failed'
            return dict(status='failed', code=code, provider=_safe(provider),
                        latency_ms=round((time.monotonic() - start) * 1000), retry_automatic=False,
                        outcome='uncertain' if error.uncertain else 'not_confirmed')
        except AccountError:
            return dict(status='failed', code='authorization_changed', provider=_safe(provider),
                        latency_ms=round((time.monotonic() - start) * 1000), retry_automatic=False)
        except Exception:
            return dict(status='failed', code='provider_failed', provider=_safe(provider),
                        latency_ms=round((time.monotonic() - start) * 1000), retry_automatic=False,
                        outcome='uncertain')

    def collect(self, command, actor, *, authorize):
        runtime = self.runtime
        config = runtime.config.get_all()
        base = passive_report(runtime.paths.root, runtime)
        dependencies = {}
        for name in DEPENDENCIES:
            try:
                dependencies[name] = _safe(version(name))
            except PackageNotFoundError:
                dependencies[name] = None
        plugins = []
        for pid, record in list(runtime.plugins.records.items())[:200]:
            manifest = record['manifest']
            secret_fields = [key for key, definition in manifest.get('settings', {}).items()
                             if definition.get('type') in {'secret', 'secret_list'}]
            entry = config.get('PLUGINS', {}).get(pid, {})
            provided = entry.get('settings', {}) if isinstance(entry, dict) else {}
            provided = provided if isinstance(provided, dict) else {}
            plugins.append(dict(id=_safe(pid), version=_safe(manifest.get('version', '')),
                enabled=runtime.plugins.enabled(pid),
                status='unavailable' if record.get('error') else 'available',
                credentials=dict(declared=len(secret_fields), present=sum(bool(provided.get(key)) for key in secret_fields)),
                capabilities=[_safe(cap) for cap in manifest.get('capabilities', [])[:30]]))
        checks = dict(database=self._database(), writable=self._writable(),
            local_port=self._local_port() if command['checks']['local_port'] else {'status': 'skipped', 'code': 'not_requested'},
            translation={'status': 'skipped', 'code': 'not_requested'},
            external_access={'status': 'unknown', 'code': 'requires_external_observation'})
        if command['checks']['translation']:
            checks['translation'] = self._translation(command['provider'], actor, authorize)
        mcp = config.get('MCP', {})
        report = dict(report_version=1, created_at=int(time.time()), application='ScriptNeko V3',
            environment={'python': platform.python_version(), 'platform': platform.system(),
                         'architecture': platform.machine(), 'packages': base['packages'], 'optional_packages': dependencies},
            runtime={key: base[key] for key in ('runner', 'jobs', 'chat', 'attachments') if key in base},
            installation=dict(port=runtime.settings.port, binding='loopback' if runtime.settings.host in {'127.0.0.1', '::1', 'localhost'} else 'configured_interface',
                secure_cookie=runtime.settings.secure_cookie, mcp_enabled=mcp.get('enabled') is True,
                mcp_public_origin_configured=bool(mcp.get('public_url'))),
            deployment=dict(ai_chat_enabled=config.get('AI_CHAT_ENABLED') is True),
            modules=dict(ai_team_worker_available=getattr(runtime, 'ai_team_runner', None) is not None,
                         ai_assistant_worker_available=getattr(runtime, 'ai_assistant_runner', None) is not None,
                         image_edit_worker_available=getattr(runtime,'graphic_image_edit_runner',None) is not None,
                         graphics=self._graphics()),
            plugins=plugins, recent_error_codes=self.codes.snapshot(), checks=checks,
            privacy=dict(raw_logs=False, credentials=False, game_text=False, prompts=False,
                         account_data=False, network_addresses=False, filesystem_paths=False, automatic_upload=False))
        return redact(report, _known_secrets(config, runtime.plugins))

    @staticmethod
    def bundle(report):
        raw = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')
        if len(raw) > MAX_BUNDLE:
            raise ProjectError('too_large', 'Diagnostic report exceeded its size limit')
        output = BytesIO()
        with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
            archive.writestr('report.json', raw)
            archive.writestr('README.txt', 'ScriptNeko V3 support report\n\nReview report.json before sharing.\n'
                'No report is automatically sent to support.\n'
                'The report contains allowlisted environment, checks and plugin metadata only.\n'
                'It excludes credentials, cookies, prompts, game/dialogue/chat text, account data, raw logs and database files.\n'
                'Loopback reachability does not prove public HTTPS, router or firewall accessibility.\n'
                'A successful synthetic translation checks the response format, not linguistic quality.\n')
        return output.getvalue()
