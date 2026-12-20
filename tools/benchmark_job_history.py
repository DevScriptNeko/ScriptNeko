"""Measure bounded job reads on a NEW synthetic installation, offline only.

History consists of canonically published jobs cancelled before dispatch. The
latest job of each document is really completed by the example SDK provider.
This measures archived metadata and reads, not AI throughput or a capacity SLA.
"""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import platform
import secrets
import shutil
import statistics
import sys
import time
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'src'), str(ROOT)]

from benchmark_dashboard import login
from bootstrap_admin import bootstrap
from scriptneko import create_app
from scriptneko.adapters.persistence import sqlite
from scriptneko.adapters.persistence.jobs import JobRepository
from scriptneko.services.jobs import change_job
from source_snapshot import source_files


def seed(runtime, actor, files, jobs, units, detached):
    config = runtime.config.get_all() | {'BATCH_SIZE': 50}
    project = runtime.projects.create(actor, {'folder': 'History', 'name': 'Synthetic history',
        'engine': 'workbench', 'templates': ['history'], 'status': 'paused'})
    root = runtime.paths.projects / 'History'
    latest, oldest = [], None
    for index in range(files):
        key = f'file{index:05}.json'
        rows = [{'id': str(i), 'text': f'Synthetic dialogue {i}'} for i in range(units)]
        (root / key).write_text(json.dumps({'entries': rows}), encoding='utf-8')
        first = runtime.jobs.create_file(project['id'], key, config, 'history', actor)
        oldest = oldest or first['id']
        runtime.jobs.control(first['id'], actor, 'cancel')
        prepared = runtime.jobs.prepare_file(project['id'], key, config, 'history', first)
        # One transaction per document for synthetic cancelled history. Use the
        # real publication and state machine, never forge counters or results.
        with runtime.edit_work(write=True) as work:
            runtime.jobs.authorize(work, actor, {'project_id': project['id']})
            repo = JobRepository(work.connection)
            for _ in range(jobs - 2):
                value = deepcopy(prepared)
                for batch in value['batches']:
                    batch.update(id=uuid4().hex, operation_id=uuid4().hex)
                job = runtime.jobs.publish_file(work, value, actor, project['id'])
                change_job(repo, repo.get(job['id']), 'cancel', runtime.jobs.clock())
            if detached:
                # Explicit historical fixture, not a production deletion API:
                # remove an unused terminal target and retain its job evidence.
                # The fresh job below must adopt a NEW ID for the same file key.
                work.connection.execute('DELETE FROM translator_editor_entries WHERE document_id=?', (first['document_id'],))
                work.connection.execute('DELETE FROM documents WHERE id=?', (first['document_id'],))
            work.commit()
        job = runtime.jobs.create_file(project['id'], key, config, 'history', actor, fresh=True)
        for _ in range(math.ceil(units / 50) + 2):
            result = runtime.jobs.run_once(job['id'])
            if result is not None and result['state'] == 'completed':
                break
            if result is None or result['state'] not in {'running', 'queued', 'export_pending'}:
                state = result['state'] if result else None
                code = result.get('error_code') if result else None
                raise AssertionError(f'Offline SDK job failed (state={state!r}, code={code!r})')
        else:
            raise AssertionError('Offline SDK job did not finish')
        latest.append(job['id'])
    return project['id'], latest, oldest


def measure(client, url, validate):
    queries, connections = Counter(), 0
    connect = sqlite.connect

    def traced(path):
        nonlocal connections
        connections += 1
        connection = connect(path)
        connection.set_trace_callback(lambda sql: queries.update([sql.split()[0].upper()]))
        return connection

    start = time.perf_counter()
    with patch.object(sqlite, 'connect', traced):
        response = client.get(url)
    seconds = time.perf_counter() - start
    if response.status_code != 200:
        raise AssertionError(f'Synthetic job read returned {response.status_code}')
    validate(response.json)
    return dict(seconds=seconds, response_bytes=len(response.data), connections=connections,
                statements=dict(queries))


def benchmark(workspace, *, files=100, jobs=100, units=20, runs=5, profile='local', detached=False):
    if (type(files) is not int or not 1 <= files <= 1000
        or type(jobs) is not int or not 2 <= jobs <= 500 or files * jobs > 10000
        or type(units) is not int or not 1 <= units <= 500
        or type(runs) is not int or not 2 <= runs <= 50 or profile not in ('local', 'team') or type(detached) is not bool):
        raise ValueError('Use 1–1000 files, 2–500 jobs/file, <=10000 jobs, 1–500 units, 2–50 reads, local/team')
    workspace = Path(workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=False)
    data = workspace / 'data'
    (data / 'game_templates').mkdir(parents=True)
    plugins = workspace / 'plugins'
    shutil.copytree(ROOT / 'examples/plugins/workbench', plugins / 'workbench')
    (data / 'config.json').write_text(json.dumps({'PLUGINS': {'workbench': {'enabled': True}}}), encoding='utf-8')
    (data / 'game_templates/history.json').write_text(json.dumps({
        'schema_version': 2, 'name': 'history', 'description': 'Synthetic job history',
        'file_extension': '.json', 'template_type': 'json',
        'config': {'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}},
    }), encoding='utf-8')
    password = secrets.token_urlsafe(32)
    actor = bootstrap('scale-admin', password, data)
    app = create_app(data, environ={}, testing=True, plugin_root=plugins)
    app.config['SCRIPTNEKO_PROFILE'] = profile
    runtime = app.extensions['scriptneko']
    try:
        with runtime.context():
            start = time.perf_counter()
            project, latest, oldest = seed(runtime, actor, files, jobs, units, detached)
            seed_seconds = time.perf_counter() - start
            client = app.test_client()
            login(client, password)

            def dashboard(value):
                visible = value['projects']
                if set(visible) != {project} or len(visible[project]['files']) != files or any(
                    f['status'] != 'completed' or f['progress'] != 100 for f in visible[project]['files'].values()):
                    raise AssertionError('Dashboard lost the latest completed document jobs')

            def job_page(value):
                total = files * jobs if detached else files
                if value['total'] != total or len(value['items']) != min(total, 50):
                    raise AssertionError('Job page exposed archived jobs as latest')
                for job in value['items']:
                    if job['document_id'] is None:
                        valid = detached and job['state'] == 'cancelled'
                    else:
                        valid = job['id'] in latest and job['state'] == 'completed'
                    if not valid:
                        raise AssertionError('Job page exposed archived jobs as latest')

            def detail(value):
                if value['id'] != latest[-1] or value['attempts_total'] != math.ceil(units / 50):
                    raise AssertionError('Completed job detail differs')

            def results(value):
                detail(value)
                expected = {str(i): 'DEMO: Synthetic dialogue ' + str(i) for i in range(units)}
                actual = {k: v for batch in value['results'] for k, v in batch['result'].items()}
                if actual != expected or value['results_total'] != math.ceil(units / 50):
                    raise AssertionError('Offline SDK results differ from the completed units')

            def archived(value):
                if value['id'] != oldest or value['state'] != 'cancelled' or value['attempts_total'] != 0:
                    raise AssertionError('Archived job detail differs')
                if detached and value['document_id'] is not None:
                    raise AssertionError('Archived job attached itself to a replacement document')

            checks = {'dashboard': ('/api/v1/dashboard', dashboard),
                'job_page': ('/api/v1/jobs', job_page),
                'job_detail': ('/api/v1/jobs/' + latest[-1], detail),
                'job_results': ('/api/v1/jobs/' + latest[-1] + '?include_result=true', results),
                'archived_detail': ('/api/v1/jobs/' + oldest, archived)}
            samples = {name: [measure(client, url, validate) for _ in range(runs)]
                       for name, (url, validate) in checks.items()}
            # Verify every list page, including rows beyond the measured page.
            total = files * jobs if detached else files
            pages = [client.get(f'/api/v1/jobs?page={page}&per_page=100').json
                     for page in range(1, math.ceil(total / 100) + 1)]
            identities = [j['id'] for page in pages for j in page['items']]
            if len(identities) != total or len(set(identities)) != total or (
                    not detached and identities != list(reversed(latest))):
                raise AssertionError('Job pages omitted, duplicated or reordered document jobs')
            with runtime.edit_work() as work:
                counts = {table: work.connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
                          for table in ('translation_jobs', 'translation_batches', 'translation_attempts',
                                        'translator_editor_history')}
                if (counts['translation_jobs'] != files * jobs
                    or counts['translation_batches'] != files * jobs * math.ceil(units / 50)
                    or counts['translation_attempts'] != files * math.ceil(units / 50)
                    or counts['translator_editor_history'] != files * units):
                    raise AssertionError('Synthetic history counters differ from canonical work')
                if work.connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok' or work.connection.execute(
                        'PRAGMA foreign_key_check').fetchone() is not None:
                    raise AssertionError('Synthetic job database integrity failed')
    finally:
        runtime.close()
    timings = {}
    for name, values in samples.items():
        warm = sorted(v['seconds'] for v in values[1:])
        timings[name] = dict(cold_seconds=values[0]['seconds'], warm_median_seconds=statistics.median(warm),
                            warm_p95_seconds=warm[math.ceil(.95 * len(warm)) - 1], samples=values)
    report = dict(schema_version=1, synthetic=True, transport='WSGI test client', profile=profile,
        files=files, jobs_per_file=jobs, units_per_file=units, detached_history=detached,
        seed_seconds=seed_seconds, counts=counts,
        provider='offline example workbench', scope='cancelled history and completed latest jobs, not AI load',
        timings=timings, environment=dict(python=platform.python_version(), platform=platform.platform()),
        source_hashes={p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in source_files(ROOT)})
    (workspace / 'receipt.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return {key: value for key, value in report.items() if key != 'source_hashes'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path, help='Must not exist; synthetic data and receipt stay here')
    parser.add_argument('--files', type=int, default=100)
    parser.add_argument('--jobs', type=int, default=100, help='Jobs per document, including completed latest')
    parser.add_argument('--units', type=int, default=20)
    parser.add_argument('--runs', type=int, default=5)
    parser.add_argument('--profile', choices=('local', 'team'), default='local')
    parser.add_argument('--detached', action='store_true', help='Remove cancelled targets, then adopt replacements')
    print(json.dumps(benchmark(**vars(parser.parse_args())), indent=2))
