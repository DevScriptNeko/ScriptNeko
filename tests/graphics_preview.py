"""Isolated full application for graphics GUI acceptance; synthetic files only."""
import argparse
import json
from pathlib import Path
import sys
from contextlib import nullcontext
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from flask import redirect, request, session
import access_policy
from fixture_data import FixtureData, fixture_project_id
from test_plugin_app import application_fixture, credential_user, seed_session
from scriptneko.services.edits import Actor
from test_graphic_image_edits import FakeEditor
from test_project_graphics import png


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--empty-plugins', action='store_true')
    args = parser.parse_args()
    with (TemporaryDirectory() if args.empty_plugins else nullcontext()) as directory, \
            application_fixture(plugin_root=Path(directory) if directory else None) as app:
        runtime = app.extensions['scriptneko']
        image_editor=FakeEditor(png('blue'))
        runtime.graphic_image_edits.provider=image_editor
        runtime.graphic_image_edit_runner.provider=image_editor
        projects = {}

        def login():
            user_id = request.args.get('user', default=1, type=int)
            if user_id not in (1, 2):
                return {'error': 'Invalid fixture account'}, 400
            session.clear()
            session.update(seed_session(credential_user(user_id)))
            project_id = request.args.get('project_id')
            if project_id in projects:
                return redirect('/editor/' + projects[project_id] + '/?project_id=' + project_id + '#tab=graphics')
            return redirect('/editor/Fixture/')

        def project():
            folder = 'GraphicsGUI-' + uuid4().hex
            created = runtime.projects.create(1, {'folder': folder, 'name': 'Synthetic graphics project', 'templates': ['fixture']})
            project_id = created['id']
            projects[project_id] = folder
            runtime.projects.assign(1, project_id, 2, roles=['graphics_editor'])
            (runtime.paths.projects / folder / 'dialogue.json').write_text(
                json.dumps({'entries': [{'id': 'one', 'text': 'Synthetic image localization context'}]}), encoding='utf-8')
            runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, 'dialogue.json'),
                [{'unit_id': 'one', 'source_text': 'Synthetic image localization context', 'target_text': 'Kontekst lokalizacji grafiki'}])
            return {'project_id': project_id, 'url': '/editor/' + folder + '/?project_id=' + project_id + '#tab=graphics'}

        app.add_url_rule('/__fixture_login', endpoint='graphics_fixture_login', view_func=login)
        app.add_url_rule('/__fixture_image_run',endpoint='graphics_fixture_image_run',
                         view_func=lambda:dict(success=True,job_id=runtime.graphic_image_edit_runner.run_once()),methods=['POST'])
        app.add_url_rule('/__fixture_health', endpoint='graphics_fixture_health', view_func=lambda: {'fixture': True})
        app.add_url_rule('/__fixture_graphics_project', endpoint='graphics_fixture_project', view_func=project, methods=['POST'])
        access_policy.PUBLIC.update({'graphics_fixture_login', 'graphics_fixture_health'})
        access_policy.ADMIN.add('graphics_fixture_project')
        access_policy.ADMIN.add('graphics_fixture_image_run')
        assert fixture_project_id(runtime, 'Fixture')
        app.run(host='127.0.0.1', port=args.port, use_reloader=False, threaded=True)


if __name__ == '__main__':
    main()
