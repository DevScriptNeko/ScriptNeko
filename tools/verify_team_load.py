"""Concurrent HTTPS reads, edits and receipt retries on NEW synthetic data.

Uses the owned TLS deployment gate on Linux/WSL. No external address, provider,
system service or existing installation. A bounded diagnostic, not a capacity SLA.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
import json
import math
from pathlib import Path
import secrets
import sqlite3
import statistics
import sys
import threading
import time

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'src'), str(ROOT)]

from benchmark_dashboard import seed as seed_scale
from scriptneko import create_app
from verify_team_tls import login, require, seed, verify


@dataclass(frozen=True)
class Parameters:
    clients: int = 8
    files: int = 1000
    duration: int = 180

    def __post_init__(self):
        if (type(self.clients) is not int or not 2 <= self.clients <= 16
                or type(self.files) is not int or not self.clients <= self.files <= 5000
                or type(self.duration) is not int or not 10 <= self.duration <= 3600):
            raise ValueError('Use 2–16 clients, clients–5000 files and 10–3600 seconds')


def prepare(data, password, parameters):
    fixture = seed(data, password)
    app = create_app(data, environ={}, testing=True)
    runtime = app.extensions['scriptneko']
    try:
        with runtime.context():
            recipe = runtime.recipes.get(fixture['admin_id'], 'tls')['template'] | {'name': 'scale'}
            runtime.recipes.execute(fixture['admin_id'], {
                'operation_id': secrets.token_hex(16), 'revision': None, 'recipe': recipe})
            seed_scale(runtime, fixture['admin_id'], 1, parameters.files, True)
            with runtime.project_work() as work:
                project = work.projects.at_location('Scale00000')
            require(project is not None, 'Synthetic load project missing')
            entries = [e for e in runtime.editing.entries(project.id) if e['unit_id'] == 'two']
            members = []
            for index in range(parameters.clients):
                user = runtime.accounts.create(fixture['admin_id'], f'load-qa-{index}', password)
                runtime.projects.assign(fixture['admin_id'], project.id, user['id'], roles=['editor'])
                members.append({'id': user['id'], 'username': user['username'], 'entry': entries[index]})
            fixture.update(load_project_id=project.id, members=members, data=data)
            return fixture
    finally:
        runtime.close()


def summarize(values):
    ordered = sorted(values)
    return {'count': len(ordered), 'p50_seconds': statistics.median(ordered),
            'p95_seconds': ordered[math.ceil(.95 * len(ordered)) - 1], 'max_seconds': ordered[-1]}


def exercise(stack, base, cert, fixture, password, steps, *, parameters):
    stopped = threading.Event()
    started = []
    barrier = threading.Barrier(parameters.clients, action=lambda: started.append(time.monotonic()))
    project = fixture['load_project_id']

    def worker(index):
        member = fixture['members'][index]
        entry = member['entry']
        path = f'/api/v1/projects/{project}/documents/{entry["document_id"]}/entries'
        edit_path = path + '/' + str(entry['id'])
        timings = {kind: [] for kind in ('dashboard', 'read', 'edit', 'retry')}
        rounds, revision, text = 0, entry['revision'], None
        try:
            with requests.Session() as client:
                client.trust_env, client.verify = False, str(cert)
                login(client, base, member['username'], password)
                barrier.wait(timeout=30)

                def request(kind, method, url, body=None):
                    began = time.monotonic()
                    response = client.request(method, base + url, json=body, timeout=30)
                    timings[kind].append(time.monotonic() - began)
                    require(response.status_code == 200, 'Concurrent HTTPS request failed: ' + kind)
                    return response.json()

                def current():
                    records = request('read', 'GET', path)['dialogues']
                    return next(row for row in records if row['id'] == entry['id'])

                while time.monotonic() < started[0] + parameters.duration and not stopped.is_set():
                    dashboard = request('dashboard', 'GET', '/api/v1/dashboard')
                    require(set(dashboard['projects']) == {project} and not dashboard['is_admin'],
                            'Concurrent dashboard leaked a project')
                    files = dashboard['projects'][project]['files']
                    require(len(files) == parameters.files and all(
                        value['status'] == 'pending' and value['progress'] == 50 for value in files.values()),
                        'Concurrent historical projection differs')
                    before = current()
                    require(before['revision'] == revision, 'Another client overwrote an owned entry')
                    text = f'Synthetic client {index}, round {rounds}: zażółć 🐈\nHTTPS'
                    command = {'expected_revision': revision, 'operation_id': secrets.token_hex(16),
                               'changes': {'target_text': text}}
                    result = request('edit', 'PATCH', edit_path, command)
                    saved = result['entries'][0]
                    require(saved['target_text'] == text and saved['revision'] == revision + 1
                            and saved['last_edited_by'] == member['id']
                            and saved['last_edited_ip'] == '127.0.0.1', 'Concurrent edit receipt differs')
                    require(request('retry', 'PATCH', edit_path, command) == result,
                            'Concurrent retry lost its receipt')
                    revision += 1
                    require(current()['revision'] == revision, 'Concurrent retry added a revision')
                    rounds += 1
                require(rounds > 0, 'A concurrent client made no progress')
                final = current()
                require(final['target_text'] == text and final['revision'] == revision,
                        'Final HTTPS read differs from the saved edit')
            return {'client': index, 'rounds': rounds, 'revision': revision, 'timings': timings}
        except BaseException:
            stopped.set()
            barrier.abort()
            raise

    with ThreadPoolExecutor(max_workers=parameters.clients) as pool:
        clients = list(pool.map(worker, range(parameters.clients)))
    elapsed = time.monotonic() - started[0]
    steps.append('concurrent_tls_sessions_authorized_large_dashboard_reads')
    steps.append('independent_canonical_edits_unicode_audit_and_receipt_retries')
    # Inspect only the generated installation, read-only, while the server owns
    # its lease. We never take another writer or modify an active installation.
    database = (fixture['data'] / 'translator.db').resolve()
    with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as connection:
        for member, result in zip(fixture['members'], clients, strict=True):
            history = connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE entry_id=?',
                                         (member['entry']['id'],)).fetchone()[0]
            require(history == result['rounds'], 'A retried edit duplicated audit history')
        require(connection.execute('PRAGMA quick_check').fetchall() == [('ok',)], 'Generated SQLite integrity failed')
        require(not connection.execute('PRAGMA foreign_key_check').fetchall(), 'Generated foreign key check failed')
    steps.append('final_revisions_and_history_match_successful_edits_sqlite_integrity')
    report = {'clients': parameters.clients, 'files': parameters.files, 'requested_seconds': parameters.duration,
              'elapsed_seconds': elapsed, 'rounds_per_client': [c['rounds'] for c in clients],
              'successful_edits': sum(c['rounds'] for c in clients),
              'latencies': {kind: summarize([value for client in clients for value in client['timings'][kind]])
                            for kind in clients[0]['timings']},
              'scope': 'synthetic small sources, no jobs/providers/browser/realtime capacity claim'}
    (fixture['data'].parent / 'workload.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'workload': report}, indent=2), flush=True)


def run(output, nginx, parameters):
    return verify(output, nginx, prepare=partial(prepare, parameters=parameters),
                  scenario=partial(exercise, parameters=parameters), scope='concurrent synthetic HTTPS clients')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='Must not exist')
    parser.add_argument('--nginx', default='nginx')
    parser.add_argument('--clients', type=int, default=8)
    parser.add_argument('--files', type=int, default=1000)
    parser.add_argument('--duration', type=int, default=180)
    args = parser.parse_args()
    settings = Parameters(args.clients, args.files, args.duration)
    sys.exit(run(args.output, args.nginx, settings))
