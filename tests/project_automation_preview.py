"""Disposable real-HTTP Madman browser fixture; every provider is synthetic."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import sys
from threading import Thread
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
from flask import redirect, session
import access_policy
from test_plugin_app import application_fixture, credential_user, project_id, seed_session
from scriptneko.sdk import TranslationResponse


def synthetic_generate(_provider, request, config):
    if not request.max_output_tokens or request.max_output_tokens > 32768:
        raise AssertionError('The browser fixture requires a bounded real provider request')
    if config.get('MAX_RETRIES') != 0:
        raise AssertionError('A Madman provider must not hide SDK retries')
    if request.surface == 'madman':
        return TranslationResponse(json.dumps({'glossary': [{'term': 'Hello', 'trans': 'Cześć'}],
            'story_context': 'Synthetic greeting scene.', 'characters': []}), 25)
    if 'HOST TRANSLATION CONTRACT:' in request.system:
        translated = []
        for line in request.user.splitlines():
            key, _, original = line.split('::', 2)
            translated.append(key + '::' + ('Cześć!' if original.startswith('Hello') else 'Witaj!'))
        return TranslationResponse('\n'.join(translated), 25)
    payload = json.loads(request.user)
    return TranslationResponse(json.dumps([dict(entry_id=row['entry_id'], target_text=row['candidate_text'],
        rationale='Synthetic reviewer', issues=[], verdict='accept') for row in payload['entries']]), 25)


@contextmanager
def preview():
    with application_fixture() as app:
        runtime = app.extensions['scriptneko']
        source = runtime.paths.projects / 'Fixture' / 'madman.json'
        source.write_text(json.dumps({'entries': [{'id': 'one', 'text': 'Hello!'},
                                                {'id': 'two', 'text': 'Welcome!'}]}), encoding='utf8')
        runtime.plugins.generate = synthetic_generate
        pid = project_id()
        errors = []

        def login():
            session.clear()
            session.update(seed_session(credential_user(1)))
            return redirect('/editor/Fixture/?project_id=' + pid)

        def health():
            return {'fixture': True, 'project_id': pid, 'synthetic_providers': True, 'worker_errors': errors}

        app.add_url_rule('/__fixture_login', endpoint='madman_fixture_login', view_func=login)
        app.add_url_rule('/__fixture_health', endpoint='madman_fixture_health', view_func=health)
        access_policy.PUBLIC.update({'madman_fixture_login', 'madman_fixture_health'})

        def worker():
            with runtime.context():
                while not runtime.closing.wait(.25):
                    try:
                        runtime.project_automation.run_once('synthetic-browser-parent')
                        runtime.ai_team_runner.run_once()
                    except Exception as error:
                        errors.append(type(error).__name__)
                        traceback.print_exc()
                        break

        thread = Thread(target=worker, daemon=True, name='synthetic-madman-browser')
        thread.start()
        try:
            yield app
        finally:
            runtime.closing.set()
            thread.join(5)
            access_policy.PUBLIC.difference_update({'madman_fixture_login', 'madman_fixture_health'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=20590)
    args = parser.parse_args()
    with preview() as app:
        app.run(host='127.0.0.1', port=args.port, use_reloader=False, threaded=True)


if __name__ == '__main__':
    main()