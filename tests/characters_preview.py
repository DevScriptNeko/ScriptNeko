"""Disposable character workspace fixture with real parsed speakers and no network."""

import argparse
from copy import deepcopy
from pathlib import Path
import json
import sys
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from flask import redirect, request, session

import access_policy
from fixture_data import FixtureData
from scriptneko.services.edits import Actor
from test_plugin_app import application_fixture, credential_user, data, seed_session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=20274)
    options = parser.parse_args()
    forbidden = []

    def no_transport(method, url, **kwargs):
        forbidden.append(url)
        raise AssertionError('Character workspace tests must never contact metadata or AI providers')

    with application_fixture() as app, patch('requests.request', side_effect=no_transport):
        runtime = app.extensions['scriptneko']
        saved = runtime.recipes.get(1, 'fixture')
        recipe = deepcopy(saved['template'])
        recipe['config']['mapping']['speaker'] = {'pointer': '/speaker'}
        runtime.recipes.execute(1, dict(operation_id=uuid4().hex, revision=saved['revision'], recipe=recipe))
        runtime.config.update({'PLUGINS': {'vndb': {'enabled': False}}})

        def login():
            identity = request.args.get('user', default=1, type=int)
            if identity not in (1, 2):
                return {'error': 'Invalid fixture account'}, 400
            session.clear()
            session.update(seed_session(credential_user(identity)))
            return redirect('/editor/Fixture/')

        def case():
            folder = 'Characters-' + uuid4().hex
            project = runtime.projects.create(1, {'folder': folder, 'name': folder, 'templates': ['fixture']})
            rows = [
                dict(id='one', text='Hello, Alice.', speaker='Alice'),
                dict(id='two', text='A second Alice line.', speaker='Alice'),
                dict(id='three', text='An internal speaker code.', speaker='ALICE_CODE'),
                dict(id='four', text='ねえ、聞いている？', speaker=' 日本語 '),
                dict(id='five', text='The wind rustled through the trees.', speaker=''),
                dict(id='six', text='An entry without a declared speaker.'),
                dict(id='seven', text='Hello, Bob.', speaker='Bob'),
            ]
            (runtime.paths.projects / folder / 'dialogue.json').write_text(
                json.dumps({'entries': rows}, ensure_ascii=False), encoding='utf-8')
            runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, 'dialogue.json'),
                                         [dict(unit_id=row['id'], source_text=row['text'],
                                               speaker=row.get('speaker'), order=index)
                                          for index, row in enumerate(rows)])
            data().grant(2, folder, 1)
            return {'fixture': True, 'project_id': project['id'], 'folder': folder}

        app.add_url_rule('/__fixture_login', endpoint='characters_fixture_login', view_func=login)
        app.add_url_rule('/__fixture_health', endpoint='characters_fixture_health', view_func=lambda: {'fixture': True})
        app.add_url_rule('/__fixture_characters_case', endpoint='characters_fixture_case', view_func=case, methods=['POST'])
        app.add_url_rule('/__fixture_characters_network', endpoint='characters_fixture_network',
                         view_func=lambda: {'forbidden': list(forbidden)})
        access_policy.PUBLIC.update({'characters_fixture_login', 'characters_fixture_health'})
        access_policy.ADMIN.update({'characters_fixture_case', 'characters_fixture_network'})
        app.run(host='127.0.0.1', port=options.port, use_reloader=False, threaded=True)


if __name__ == '__main__':
    main()
