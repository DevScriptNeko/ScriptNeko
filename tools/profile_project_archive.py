"""Measure synthetic ZIP upload/recovery in a temporary app, never user data."""
import argparse
import cProfile
import hashlib
import json
from pathlib import Path
import pstats
import random
import subprocess
import sys
from time import perf_counter
import tracemalloc
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT / 'src')]


def build_archive(path, count, size):
    expected, rng = {}, random.Random(20261001)
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as output:
        for i in range(count):
            group = f'sceny_żółć/{i // 100:03}'
            expected['sceny_żółć'] = expected[group] = ['directory']
            extension = ('json', 'xml', 'csv', 'txt', 'bin')[i % 5]
            name = f'{group}/日本語-{i:04}.{extension}'
            headers = {'json':'{"entries":[{"id":"one","text":"Zażółć 日本語"}]}',
                       'xml':'<dialogue>Zażółć 日本語</dialogue>', 'csv':'id,text\none,Zażółć 日本語\n',
                       'txt':'Zażółć 日本語\n'}
            payload = rng.randbytes(size) if extension == 'bin' else headers[extension].encode().ljust(size, b' ')
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            output.writestr(info, payload, compresslevel=1)
            expected[name] = ['file', len(payload), hashlib.sha256(payload).hexdigest()]
            if i % 100 == 0:
                empty = f'empty-{i // 100:03}'
                output.writestr(zipfile.ZipInfo(empty + '/', date_time=(2026, 1, 1, 0, 0, 0)), b'')
                expected[empty] = ['directory']
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--files', type=int, default=1000)
    parser.add_argument('--file-kib', type=int, default=32)
    parser.add_argument('--profile', choices=('local', 'team'), default='local')
    parser.add_argument('--trace', action='store_true', help='Add cProfile/tracemalloc overhead explicitly')
    parser.add_argument('--output', required=True, type=Path, help='New directory for synthetic measurements')
    args = parser.parse_args()
    if not 1 <= args.files <= 4950 or not 1 <= args.file_kib <= 512 or args.files * args.file_kib > 256 * 1024:
        parser.error('Use 1..4950 files, 1..512 KiB/file and at most 256 MiB expanded data')
    args.output.mkdir(parents=True, exist_ok=False)
    from test_plugin_app import application_fixture, authenticate
    from scriptneko.adapters.project_import_recovery import ImportPublication, inventory
    with application_fixture() as app:
        app.config['SCRIPTNEKO_PROFILE'] = args.profile
        runtime = app.extensions['scriptneko']
        archive = runtime.paths.root / 'synthetic.zip'
        expected = build_archive(archive, args.files, args.file_kib * 1024)
        if archive.stat().st_size >= app.config['MAX_CONTENT_LENGTH'] - 4096:
            parser.error('Synthetic ZIP exceeds the HTTP budget; reduce the sample size')
        client = app.test_client()
        authenticate(client)
        results = []
        for phase, folder in (('upload', 'LargeFresh'), ('recovery', 'LargeRecovered')):
            if phase == 'recovery':
                child = subprocess.run([sys.executable, str(ROOT / 'tests/project_import_crash.py'),
                    str(runtime.paths.database), str(runtime.paths.projects), str(archive), folder, 'after_publish'],
                    capture_output=True, timeout=180)
                assert child.returncode == 73, child.stderr.decode(errors='replace')
            times = {'extract_seconds':0.0, 'prepare_seconds':0.0}
            extract, prepare = runtime.project_archives.extract, ImportPublication.prepare
            def measured_extract(*args, **kwargs):
                started = perf_counter()
                try:
                    return extract(*args, **kwargs)
                finally:
                    times['extract_seconds'] += perf_counter() - started
            def measured_prepare(self, *args, **kwargs):
                started = perf_counter()
                try:
                    return prepare(self, *args, **kwargs)
                finally:
                    times['prepare_seconds'] += perf_counter() - started
            profiler = cProfile.Profile()
            if args.trace:
                tracemalloc.start()
                profiler.enable()
            started = perf_counter()
            with patch.object(runtime.project_archives, 'extract', measured_extract), \
                    patch.object(ImportPublication, 'prepare', measured_prepare), archive.open('rb') as incoming:
                response = client.post('/api/v1/projects/imports', data={'name':'Literal <project>',
                    'folder':folder, 'upload_id':'a' * 32, 'file':(incoming, 'synthetic.zip')})
            elapsed = perf_counter() - started
            peak = None
            if args.trace:
                profiler.disable()
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                profiler.dump_stats(str(args.output / (phase + '.prof')))
                with (args.output / (phase + '.txt')).open('w', encoding='utf-8') as stream:
                    pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats('cumulative').print_stats(40)
            assert response.status_code == 201, response.status_code
            inventory(runtime.paths.projects / folder, expected)
            assert len(response.json['files']) == args.files - args.files // 5
            results.append({'phase':phase, 'http_seconds':elapsed, **times, 'python_peak_bytes':peak,
                            'response_bytes':len(response.data)})
            print(json.dumps(results[-1]), flush=True)
        summary = {'files':args.files, 'zip_entries':args.files + (args.files + 99) // 100,
                   'expanded_bytes':args.files * args.file_kib * 1024, 'zip_bytes':archive.stat().st_size,
                   'profile':args.profile, 'traced':args.trace, 'measurements':results}
        (args.output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
