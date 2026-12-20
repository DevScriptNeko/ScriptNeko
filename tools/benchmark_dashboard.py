"""Measure the real dashboard on a NEW synthetic workspace, without a listener.

No worker, provider call, public tunnel or existing installation is used.
Timing is diagnostic; deterministic query budgets belong to regression tests.
"""
import argparse
from collections import Counter
import cProfile
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import secrets
import statistics
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'src'), str(ROOT)]

from bootstrap_admin import bootstrap
from scriptneko import create_app
from scriptneko.adapters.persistence import sqlite
from scriptneko.adapters.persistence.queue_baselines import BaselinesRepository
from scriptneko.adapters.persistence.projects import DocumentsRepository
from scriptneko.bootstrap.queue_migration import capture
from scriptneko.services.edits import Actor
from source_snapshot import source_files


def seed(runtime, actor_id, projects, files, historical):
    """Seed initial adoption and migration evidence, not a review UI benchmark."""
    for index in range(projects):
        folder = f'Scale{index:05}'
        project = runtime.projects.create(actor_id, {'folder': folder, 'name': folder,
            'templates': ['scale'], 'status': 'paused'})
        root = runtime.paths.projects / folder
        if historical:
            (root / 'output').mkdir()
        for number in range(files):
            key = f'file{number:05}.json'
            units = [{'id': 'one', 'text': 'Synthetic benchmark dialogue'}]
            if historical:
                units.append({'id': 'two', 'text': 'Synthetic second dialogue'})
            (root / key).write_text(json.dumps({'entries': units}), encoding='utf-8')
        if historical:
            actor = Actor(actor_id)
            model = {'id': project['id'], 'folder': folder, 'metadata': json.dumps(project)}
            # A synthetic source fixture uses the canonical initial importer in
            # one project transaction; no repeated project-wide review scans.
            with runtime.edit_work(write=True) as work:
                documents = DocumentsRepository(work.connection)
                for number in range(files):
                    key = f'file{number:05}.json'
                    document_id = documents.ensure(project['id'], key)
                    conflicts = runtime.editing.import_units_in_work(work, actor, project['id'], document_id, [
                        {'unit_id': 'one', 'source_text': 'Synthetic benchmark dialogue', 'target_text': ''},
                        {'unit_id': 'two', 'source_text': 'Synthetic second dialogue', 'order': 1}])
                    if conflicts:
                        raise AssertionError('Synthetic initial adoption conflicted')
                    marker = 'output/' + key + '.progress'
                    raw = b'["one"]'
                    (root / marker).write_bytes(raw)
                    baseline = capture(runtime, work, model, key, {'progress': (marker, raw)})
                    if baseline['issues'] or set(baseline['completed']) != {'one'}:
                        raise AssertionError('Synthetic historical evidence is invalid')
                    BaselinesRepository(work.connection).save(project['id'], key, baseline)
                work.commit()
            runtime.edits.publish()


def login(client, password):
    page = client.get('/login')
    token = re.search(r'name="csrf-token" content="([^"]+)"', page.text)
    if page.status_code != 200 or token is None:
        raise AssertionError('Synthetic login page unavailable')
    response = client.post('/api/v1/session/login', json={
        'username': 'scale-admin', 'password': password, 'challenges': {},
    }, headers={'X-CSRF-Token': token[1]})
    if response.status_code != 200 or not response.json['success']:
        raise AssertionError('Synthetic login failed')


def measure(client, projects, files, historical):
    queries = Counter()
    connections = 0
    connect = sqlite.connect

    def traced(path):
        nonlocal connections
        connections += 1
        connection = connect(path)
        connection.set_trace_callback(lambda sql: queries.update([sql.split()[0].upper()]))
        return connection

    started = time.perf_counter()
    with patch.object(sqlite, 'connect', traced):
        response = client.get('/api/v1/dashboard')
    seconds = time.perf_counter() - started
    if response.status_code != 200:
        raise AssertionError(f'Dashboard returned {response.status_code}')
    data = response.json
    if len(data['projects']) != projects or any(len(p['files']) != files for p in data['projects'].values()):
        raise AssertionError('Dashboard omitted synthetic projects or files')
    if any(item['status'] != 'pending' or item['progress'] != (50 if historical else 0)
           for p in data['projects'].values() for item in p['files'].values()):
        raise AssertionError('Unexpected synthetic file state')
    return {'seconds': seconds, 'response_bytes': len(response.data),
            'connections': connections, 'statements': dict(queries)}


def benchmark(workspace, *, projects=1000, files=1, runs=5, profile='local', historical=False):
    if (type(projects) is not int or not 1 <= projects <= 5000
            or type(files) is not int or not 1 <= files <= 10000
            or projects * files > 20000 or type(runs) is not int or not 2 <= runs <= 50
            or profile not in ('local', 'team') or type(historical) is not bool):
        raise ValueError('Use 1–5000 projects, 1–10000 files, <=20000 total files, 2–50 runs, local/team')
    workspace = Path(workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=False)
    data = workspace / 'data'
    (data / 'game_templates').mkdir(parents=True)
    (data / 'config.json').write_text(json.dumps({'PLUGINS': {'gemini': {'enabled': False}}}), encoding='utf-8')
    (data / 'game_templates/scale.json').write_text(json.dumps({
        'schema_version': 2, 'name': 'scale', 'description': 'Synthetic benchmark',
        'file_extension': '.json', 'template_type': 'json',
        'config': {'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}},
    }), encoding='utf-8')
    password = secrets.token_urlsafe(32)
    actor_id = bootstrap('scale-admin', password, data)
    app = create_app(data, environ={}, testing=True)
    app.config['SCRIPTNEKO_PROFILE'] = profile
    runtime = app.extensions['scriptneko']
    try:
        with runtime.context():
            started = time.perf_counter()
            seed(runtime, actor_id, projects, files, historical)
            seed_seconds = time.perf_counter() - started
            client = app.test_client()
            login(client, password)
            samples = [measure(client, projects, files, historical) for _ in range(runs)]
            with cProfile.Profile() as profiler:
                measure(client, projects, files, historical)
            profiler.dump_stats(workspace / 'dashboard.pstats')
    finally:
        runtime.close()
    warm = sorted(sample['seconds'] for sample in samples[1:])
    report = {'schema_version': 1, 'synthetic': True, 'transport': 'WSGI test client',
        'profile': profile, 'projects': projects, 'files_per_project': files,
        'historical_baselines': historical, 'seed_seconds': seed_seconds,
        'cold_seconds': samples[0]['seconds'], 'warm_median_seconds': statistics.median(warm),
        'warm_p95_seconds': warm[math.ceil(.95 * len(warm)) - 1], 'samples': samples,
        'environment': {'python': platform.python_version(), 'platform': platform.platform()},
        'source_hashes': {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in source_files(ROOT)}}
    (workspace / 'receipt.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return {key: value for key, value in report.items() if key != 'source_hashes'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path, help='Must not exist; synthetic data and receipt stay here')
    parser.add_argument('--projects', type=int, default=1000)
    parser.add_argument('--files', type=int, default=1, help='Files per project')
    parser.add_argument('--runs', type=int, default=5, help='First read is cold; subsequent reads are warm')
    parser.add_argument('--profile', choices=('local', 'team'), default='local')
    parser.add_argument('--historical', action='store_true', help='Seed reviewed empty targets and historical progress')
    print(json.dumps(benchmark(**vars(parser.parse_args())), indent=2))
