"""Support report built from an allowlist; never redact arbitrary raw logs."""
from contextlib import closing
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import platform
import sqlite3
import time

PACKAGES = ('scriptneko', 'flask', 'flask-socketio', 'waitress', 'requests', 'google-genai')
STATES = ('queued', 'running', 'paused', 'uncertain', 'failed', 'export_pending', 'completed', 'cancelled')


def report(data_dir, runtime=None):
    packages = {}
    for name in PACKAGES:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    result = {'report_version': 1, 'python': platform.python_version(),
              'platform': platform.system(), 'architecture': platform.machine(),
              'packages': packages, 'database': {'status': 'missing'},
              'runner': {'status': 'not_observed'}}
    database = Path(data_dir).resolve() / 'translator.db'
    if database.is_file() and not database.is_symlink():
        try:
            with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=2)) as conn:
                conn.execute('PRAGMA query_only=ON')
                conn.execute('SELECT 1').fetchone()
                tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                result['database'] = {'status': 'readable'}
                if 'schema_migrations' in tables:
                    # User-controlled labels, SQL, paths and IDs never enter the report.
                    result['database']['schema'] = conn.execute('SELECT count(*) FROM schema_migrations').fetchone()[0]
                if 'translation_jobs' in tables:
                    counts = dict(conn.execute('SELECT state,count(*) FROM translation_jobs GROUP BY state'))
                    result['jobs'] = {state: counts.get(state, 0) for state in STATES}
                if 'chat_outbox' in tables:
                    result['chat'] = {
                        'pending_events': conn.execute('SELECT count(*) FROM chat_outbox').fetchone()[0],
                        'delivery_errors': conn.execute('SELECT count(*) FROM chat_outbox WHERE attempts>0').fetchone()[0],
                    }
                if {'attachment_operations', 'attachment_cleanup'} <= tables:
                    result['attachments'] = {
                        'unfinished_uploads': conn.execute("SELECT count(*) FROM attachment_operations WHERE state='pending'").fetchone()[0],
                        'pending_events': conn.execute('SELECT count(*) FROM attachment_operations WHERE event_pending=1').fetchone()[0],
                        'pending_cleanup': conn.execute('SELECT count(*) FROM attachment_cleanup').fetchone()[0],
                        'cleanup_errors': conn.execute('SELECT count(*) FROM attachment_cleanup WHERE attempts>0').fetchone()[0],
                    }
        except sqlite3.Error:
            result['database'] = {'status': 'unavailable'}
    if runtime is not None:
        last = runtime.supervisor_success
        result['runner'] = {'status': 'stopping' if runtime.closing.is_set() else
                            ('not_started' if last is None else ('healthy' if time.monotonic() - last < 15 else 'stalled')),
                            'failures': runtime.supervisor_failures}
        result['plugins'] = {'discovered': len(runtime.plugins.records),
                             'errors': sum(bool(r['error']) for r in runtime.plugins.records.values())}
        result['profile'] = runtime.app.config.get('SCRIPTNEKO_PROFILE', 'embedded')
    return result
