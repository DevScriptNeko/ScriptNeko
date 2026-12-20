"""Profile synthetic import HTTP in a temporary application; never opens user data."""
import argparse
import cProfile
import json
from pathlib import Path
import pstats
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT / 'src')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--edits', type=int, default=1000)
    parser.add_argument('--profile', choices=('local', 'team'), default='local')
    parser.add_argument('--output', type=Path, required=True, help='New directory for synthetic results')
    args = parser.parse_args()
    if not 1 <= args.edits <= 10000:
        parser.error('--edits must be between 1 and 10000')
    args.output.mkdir(parents=True, exist_ok=False)
    from test_plugin_app import application_fixture, authenticate, project_id
    from scriptneko.services.edits import Actor

    with application_fixture() as app:
        runtime = app.extensions['scriptneko']
        app.config['SCRIPTNEKO_PROFILE'] = args.profile
        client = app.test_client()
        authenticate(client)
        project = project_id()
        source = runtime.paths.projects / 'Fixture/profile.json'
        actor = Actor(user_id=1)

        def write(prefix):
            rows = [{'id': str(i), 'text': f'{prefix} {i}' + ' · Zażółć gęślą 日本語 ' * 8}
                    for i in range(args.edits + 1)]
            source.write_text(json.dumps({'entries': rows}, ensure_ascii=False), encoding='utf-8')

        write('Original source')
        initial = runtime.transfers.preview(actor, project, {'source_key': 'profile.json'})
        runtime.transfers.apply(actor, project, initial['id'], {r['key']: 'import' for r in initial['changes']})
        write('Changed source')
        base = f'/api/v1/projects/{project}/import-plans'
        preview = client.post(base, json={'source_key': 'profile.json'})
        assert preview.status_code == 200
        plan = preview.json['plan']
        choices = {row['key']: 'keep' if row['key'] == '0' else 'import' for row in plan['changes']}
        profiler = cProfile.Profile()
        started = perf_counter()
        with profiler:
            response = client.post(base + '/' + plan['id'] + '/apply', json={'choices': choices})
        elapsed = perf_counter() - started
        assert response.status_code == 200, response.status_code
        assert len(response.json['entries']) == args.edits
        with runtime.edit_work() as work:
            counts = {
                'history': work.connection.execute('SELECT COUNT(*) FROM translator_editor_history').fetchone()[0],
                'events': work.connection.execute('SELECT COUNT(*) FROM edit_outbox').fetchone()[0],
                'delivered_events': work.connection.execute('SELECT COUNT(*) FROM edit_outbox WHERE delivered_at IS NOT NULL').fetchone()[0],
            }
        assert counts['history'] == counts['events'] == args.edits
        profiler.dump_stats(str(args.output / 'apply.prof'))
        stats = pstats.Stats(profiler)
        with (args.output / 'profile.txt').open('w', encoding='utf-8') as stream:
            stats.stream = stream
            stats.strip_dirs().sort_stats('cumulative').print_stats(45)
        summary = {'profile': args.profile, 'edits': args.edits, 'source_bytes': source.stat().st_size,
                   'http_seconds': elapsed, 'response_bytes': len(response.data), **counts}
        (args.output / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
        print(json.dumps(summary))


if __name__ == '__main__':
    main()
