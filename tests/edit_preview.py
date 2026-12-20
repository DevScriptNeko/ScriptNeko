"""Full isolated application for conditional-edit browser tests; no real data."""
from fixture_data import fixture_project_id, fixture_source, seed_job

from fixture_data import FixtureData, insert_entry, insert_task
from contextlib import contextmanager
import tempfile
import shutil
import argparse
import json
from uuid import uuid4
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plugin_app import application_fixture, set_guest_policy, set_project_features, seed_session, credential_user
from flask import session, redirect, request
import access_policy
from test_plugin_app import data


@contextmanager
def external_plugins(*, synthetic_game_assets=False):
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='scriptneko-ui-plugins-') as directory:
        collection = Path(directory) / 'plugins'
        shutil.copytree(root / 'plugins', collection, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(root / 'examples/plugins/workbench', collection / 'workbench')
        shutil.copytree(root / 'examples/plugins/phrasebook', collection / 'phrasebook')
        if synthetic_game_assets:
            # Opt-in fixture only: exercise the current public SDK through the
            # real import service without requiring an archived game plugin or
            # a developer's copyrighted game installation.
            plugin = collection / 'wizard_native'
            plugin.mkdir()
            (plugin / 'plugin.json').write_text(json.dumps({
                'id': 'wizard_native', 'name': 'Synthetic native wizard fixture',
                'version': '1.0.0', 'api_version': 2, 'min_sdk': '2.20.0',
                'enabled_by_default': True,
                'capabilities': ['formats', 'archive_codecs', 'game_profiles'],
                'formats': ['wizard_native:text'],
                'archive_codecs': ['wizard_native:archive'],
                'game_profiles': ['wizard_native:scene'],
            }), encoding='utf-8')
            (plugin / 'plugin.py').write_text('''from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource
from test_game_asset_workspace import ArchiveCodec, TextCodec

class Archive(ArchiveCodec):
    codec_id = 'wizard_native:archive'

class Text(TextCodec):
    format_id = 'wizard_native:text'

def setup(context):
    context.register_format(Text())
    context.register_archive_codec(Archive())
    context.register_game_profile(GameProfile('wizard_native:scene', '1.0.0',
        'Invented wizard archive', 'Synthetic JSON envelope', 'Test data only', (
            GameSource('scene.int', CodecRef('wizard_native:archive', '1.0.0'), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('wizard_native:text', '1.0.0')),
            )),)))
''', encoding='utf-8')
        yield collection


@contextmanager
def external_themes():
    from author_fixture import write_author_theme
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='scriptneko-ui-themes-') as directory:
        collection = Path(directory) / 'appearance'
        shutil.copytree(root / 'examples/themes', collection)
        write_author_theme(collection)
        yield collection


def isolate_native_overlay(runtime):
    """Keep local API validation, membership checks and credential issuance real."""
    launcher = runtime.native_launcher
    if sys.platform != 'win32' or runtime.device_connections.launch is not launcher:
        return

    def preview_launch(project_id, token, language, *, actor_id, hidden=False):
        # Editor startup prepares a hidden overlay. Browser fixtures must not
        # spawn desktop processes or contact a separate local installation.
        if runtime.closing.is_set() or not launcher.helper.is_file():
            from scriptneko.services.edits import EditError
            raise EditError('unavailable', 'Native overlay is unavailable')

    runtime.device_connections.launch = preview_launch


def install_translator_helpers(app, runtime):
    """Private, bounded seeds for disposable translator browser scenarios.

    No runner or provider starts here. Source files still enter the database
    through the public document-sync command in the acceptance tests. State
    transitions preserve the repository's control-revision trigger, so pause
    receipts are verified against real persisted state rather than fake reads.
    """
    import re
    import time
    from scriptneko.adapters.persistence.jobs import JobRepository

    def scoped_project(connection, body, fields):
        if not isinstance(body, dict) or set(body) != set(fields):
            return None
        identity = body.get('project_id')
        if not isinstance(identity, str) or not re.fullmatch('[a-f0-9]{32}', identity):
            return None
        row = connection.execute('SELECT id,folder FROM projects WHERE id=? AND metadata IS NOT NULL',
                                 (identity,)).fetchone()
        if row is None or not re.fullmatch('WorkspaceTranslator-[a-f0-9]{32}', row['folder']):
            return None
        directory = (runtime.paths.projects / row['folder']).resolve()
        if not directory.is_relative_to(runtime.paths.projects.resolve()) or not directory.is_dir():
            return None
        return dict(row) | {'directory': directory}

    def failure(message, status=400):
        return {'success': False, 'error': message}, status

    def sources():
        body = request.get_json(silent=True)
        fields = ('project_id', 'count', 'units_per_file') if isinstance(body, dict) and 'units_per_file' in body else ('project_id', 'count')
        with runtime.project_work() as work:
            project = scoped_project(work.connection, body, fields)
        units = body.get('units_per_file', 1) if isinstance(body, dict) else 0
        if (project is None or type(body['count']) is not int or not 1 <= body['count'] <= 100
                or type(units) is not int or not 1 <= units <= 100 or body['count'] * units > 100):
            return failure('Expected a bounded synthetic translator project and source count')
        files = [f'scene-{index:02}.json' for index in range(body['count'])]
        if any((project['directory'] / key).exists() for key in files):
            return failure('Synthetic source already exists', 409)
        if units > 1:
            recipe = runtime.recipes.get(1, 'fixture')
            if recipe['template']['config']['mapping'].get('speaker', {}).get('pointer') != '/speaker':
                source_format = recipe['template']
                source_format['config']['mapping']['speaker'] = {'pointer': '/speaker'}
                runtime.recipes.execute(1, dict(operation_id=uuid4().hex, revision=recipe['revision'], recipe=source_format))
        for index, key in enumerate(files):
            with (project['directory'] / key).open('x', encoding='utf-8') as stream:
                rows = ([{'id': 'one', 'text': f'Synthetic translator source {index}'}] if units == 1 else
                        [{'id': f'line-{number:03}',
                          'text': f'Source {number:03}: Hello <b>literal & 日本語 🐈</b>',
                          'speaker': ('Setsuna-file', 'Karen-file', None, 'Unknown-file')[number % 4]}
                         for number in range(units)])
                json.dump({'entries': rows}, stream, ensure_ascii=False)
        return {'fixture': True, 'project_id': project['id'], 'files': files}

    def job_state():
        body = request.get_json(silent=True)
        with runtime.edit_work(write=True) as work:
            project = scoped_project(work.connection, body, ('project_id', 'state'))
            if project is None or body['state'] not in ('running', 'paused'):
                return failure('Expected a synthetic translator project and worker state')
            repository = JobRepository(work.connection)
            job = repository.latest(project['id'], 'dialogue.json')
            expected = 'queued' if body['state'] == 'running' else 'running'
            if job is None or job['state'] != expected:
                return failure('Synthetic job is not at the expected worker boundary', 409)
            repository.state(job['id'], body['state'], time.time())
            updated = repository.get(job['id'])
            work.commit()
        return {'fixture': True, 'project_id': project['id'], 'job_id': job['id'],
                'state': updated['state'], 'revision': updated['control_revision']}

    def attempts():
        body = request.get_json(silent=True)
        with runtime.edit_work(write=True) as work:
            project = scoped_project(work.connection, body, ('project_id', 'file_key', 'count'))
            if (project is None or type(body['count']) is not int or not 1 <= body['count'] <= 100
                    or not isinstance(body['file_key'], str)
                    or not re.fullmatch('dialogue[.]json|scene-[0-9]{2}[.]json', body['file_key'])):
                return failure('Expected a bounded synthetic translator attempt history')
            repository = JobRepository(work.connection)
            job = repository.latest(project['id'], body['file_key'])
            batches = repository.batches(job['id']) if job else []
            if not batches:
                return failure('Create a real synthetic file job before seeding its attempts', 409)
            batch = batches[0]
            number = work.connection.execute('SELECT COALESCE(MAX(number),0) FROM translation_attempts WHERE batch_id=?',
                                             (batch['id'],)).fetchone()[0]
            started = time.time() - body['count']
            records = []
            for index in range(body['count']):
                state = ('dispatched', 'received', 'failed', 'uncertain')[index % 4]
                record = {'id': uuid4().hex, 'number': number + index + 1, 'state': state}
                work.connection.execute('''INSERT INTO translation_attempts
                    (id,batch_id,number,state,started_at,finished_at,error_code) VALUES (?,?,?,?,?,?,?)''',
                    (record['id'], batch['id'], record['number'], state, started + index,
                     None if state == 'dispatched' else started + index + .5,
                     'rate_limit' if state == 'failed' else 'uncertain' if state == 'uncertain' else None))
                records.append(record)
            work.commit()
        return {'fixture': True, 'project_id': project['id'], 'file_key': body['file_key'], 'records': records}

    def batch_history():
        """Advance real, already-frozen job batches without provider calls or edits.

        Public job creation still defines batching, IDs, source rows, character
        names and request snapshots. This disposable worker boundary only seeds
        attempt responses and lifecycle states; result insertion is deliberately
        reversed to expose any positional matching in the presentation layer.
        """
        body = request.get_json(silent=True)
        states = body.get('states') if isinstance(body, dict) else None
        record_raw = body.get('record_raw', True) if isinstance(body, dict) else None
        if (not isinstance(states, list) or not 1 <= len(states) <= 50
                or type(record_raw) is not bool
                or any(state not in ('sent', 'saving', 'translated', 'error', 'uncertain') for state in states)):
            return failure('Expected bounded synthetic batch worker states')
        with runtime.edit_work(write=True) as work:
            fields = ('project_id', 'file_key', 'states', 'record_raw') if 'record_raw' in body else ('project_id', 'file_key', 'states')
            project = scoped_project(work.connection, body, fields)
            if (project is None or not isinstance(body['file_key'], str)
                    or not re.fullmatch('dialogue[.]json|scene-[0-9]{2}[.]json', body['file_key'])):
                return failure('Expected a bounded synthetic translator job')
            repository = JobRepository(work.connection)
            job = repository.latest(project['id'], body['file_key'])
            batches = repository.batches(job['id']) if job else []
            if len(batches) != len(states):
                return failure('Worker states must match real canonical job batches', 409)
            records = []
            for batch, state in zip(batches, states):
                previous = work.connection.execute('SELECT * FROM translation_attempts WHERE batch_id=? ORDER BY number DESC LIMIT 1',
                                                   (batch['id'],)).fetchone()
                number = 1 if previous is None else previous['number']
                retry = previous is not None and previous['state'] in ('failed', 'uncertain') and state not in ('error', 'uncertain')
                if retry:
                    number += 1
                identity = uuid4().hex if previous is None or retry else previous['id']
                started = time.time()
                attempt_state = {'sent': 'dispatched', 'saving': 'received', 'translated': 'received',
                                 'error': 'failed', 'uncertain': 'uncertain'}[state]
                units = batch['snapshot']['units']
                translations = {str(unit[0]): f'PL · {unit[0]} · {unit[2]}' for unit in reversed(units)}
                received = state in ('saving', 'translated')
                response_text = '\n'.join(f'{key}::{text}' for key, text in translations.items()) if received and record_raw else None
                finished = None if state == 'sent' else started + .5
                error = 'rate_limit' if state == 'error' else 'uncertain' if state == 'uncertain' else None
                if previous is None or retry:
                    work.connection.execute('''INSERT INTO translation_attempts
                        (id,batch_id,number,state,started_at,finished_at,error_code,response_text,response_tokens)
                        VALUES (?,?,?,?,?,?,?,?,?)''',
                        (identity, batch['id'], number, attempt_state, started, finished, error, response_text, 27 if response_text else None))
                else:
                    work.connection.execute('''UPDATE translation_attempts SET state=?,finished_at=?,error_code=?,
                        response_text=?,response_tokens=? WHERE id=?''',
                        (attempt_state, finished, error, response_text, 27 if response_text else None, identity))
                batch_state = {'sent': 'dispatching', 'saving': 'received', 'translated': 'applied',
                               'error': 'pending', 'uncertain': 'dispatching'}[state]
                work.connection.execute('UPDATE translation_batches SET state=?,result=? WHERE id=?',
                                        (batch_state, json.dumps(translations, ensure_ascii=False) if received else None, batch['id']))
                records.append(dict(batch_id=batch['id'], attempt_id=identity, number=number, state=state,
                                    unit_ids=[str(unit[0]) for unit in units]))
            # The fixture never runs a supervisor. A current running job keeps
            # successful old batches independent from another batch's error.
            repository.state(job['id'], 'running', time.time())
            work.commit()
        for record in records:
            runtime.presence.translation_changed(project['id'], job['id'],
                                                 batch_id=record['batch_id'], area='logs')
        return {'fixture': True, 'project_id': project['id'], 'file_key': body['file_key'], 'job_id': job['id'], 'records': records}

    def hints():
        """Send bounded real transport invalidations for a synthetic job only."""
        body = request.get_json(silent=True)
        with runtime.project_work() as work:
            project = scoped_project(work.connection, body, ('project_id', 'file_key', 'count', 'area'))
            if (project is None or type(body['count']) is not int or not 1 <= body['count'] <= 20
                    or body['area'] not in ('logs', 'workspace')
                    or not isinstance(body['file_key'], str)
                    or not re.fullmatch('dialogue[.]json|scene-[0-9]{2}[.]json', body['file_key'])):
                return failure('Expected a bounded synthetic translator hint burst')
            repository = JobRepository(work.connection)
            job = repository.latest(project['id'], body['file_key'])
            batches = repository.batches(job['id']) if job else []
            if not batches:
                return failure('Create a real synthetic job before sending its hints', 409)
        for _ in range(body['count']):
            runtime.presence.translation_changed(project['id'], job['id'],
                                                 batch_id=batches[0]['id'], area=body['area'])
        return {'fixture': True, 'project_id': project['id'], 'job_id': job['id'],
                'batch_id': batches[0]['id'], 'sent': body['count']}

    def stop_workers():
        """Acknowledge only an already-confirmed cancellation in this fixture.

        Running scenarios have no real supervisor to finish their safe stop.
        Tests must issue the public cancel command before using this boundary.
        """
        body = request.get_json(silent=True)
        with runtime.edit_work(write=True) as work:
            project = scoped_project(work.connection, body, ('project_id',))
            if project is None:
                return failure('Expected a disposable synthetic translator project')
            repository = JobRepository(work.connection)
            workers = work.connection.execute("SELECT id FROM translation_jobs WHERE project_id=? AND state='running' AND cancel_requested=1",
                                              (project['id'],)).fetchall()
            if len(workers) > 100:
                return failure('Fixture safe stop exceeds its bounded worker scope')
            for worker in workers:
                repository.state(worker['id'], 'cancelled', time.time())
            work.commit()
        return {'fixture': True, 'project_id': project['id'], 'stopped': len(workers)}

    for name, handler in [('translator_sources', sources), ('translator_job_state', job_state),
                          ('translator_attempts', attempts), ('translator_batch_history', batch_history),
                          ('translator_hints', hints),
                          ('translator_stop_workers', stop_workers)]:
        endpoint = 'fixture_' + name
        app.add_url_rule('/__' + endpoint, endpoint=endpoint, view_func=handler, methods=['POST'])
        access_policy.ADMIN.add(endpoint)  # Existing session/CSRF guards remain active.


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--wizard-speakers', action='store_true',
                        help='Configure the private fixture recipe to discover speakers in wizard ZIPs.')
    parser.add_argument('--synthetic-game-assets', action='store_true',
                        help='Install an invented native archive/profile in the disposable fixture only.')
    args = parser.parse_args()
    # Existing preview extensions replace external_plugins with a zero-argument
    # context manager. Preserve that default call protocol; only the explicit
    # native-wizard fixture opts into the new keyword.
    with external_themes() as themes, (external_plugins(synthetic_game_assets=True) if args.synthetic_game_assets else external_plugins()) as plugin_root, application_fixture(plugin_root=plugin_root, appearance_root=themes) as app:
        runtime = app.extensions['scriptneko']
        isolate_native_overlay(runtime)
        # Opening the wizard can scan Windows stores. Keep synthetic providers
        # intact and leave discovery unavailable on unsupported platforms.
        if runtime.game_library.discover is None and runtime.game_library.available():
            from scriptneko.game_library.models import DiscoveryResult
            runtime.game_library.discover = DiscoveryResult
        if args.wizard_speakers:
            from copy import deepcopy
            saved = runtime.recipes.get(1, 'fixture')
            recipe = deepcopy(saved['template'])
            recipe['config']['mapping']['speaker'] = {'pointer': '/speaker'}
            runtime.recipes.execute(1, dict(operation_id=uuid4().hex,
                                           revision=saved['revision'], recipe=recipe))
        install_translator_helpers(app, runtime)
        runtime.config.update({'PLUGINS': {'workbench': {'enabled': True}}})
        path = runtime.paths.projects / 'Fixture/dialogue.json'
        path.write_text(json.dumps({'entries':[{'id':'54.660','text':'Hot outside'}, {'id':'54.661','text':'Hello'}]}))
        with data().connection() as conn:
            for unit, source, target, order in [('54.660', 'Hot outside', 'Gorąco', 0),
                                               ('54.661', 'Hello', 'Cześć', 1)]:
                insert_entry(conn, 'Fixture', 'dialogue.json', unit_id=unit,
                             source_text=source, target_text=target, unit_order=order)
        def login():
            identity = request.args.get('user', default=1, type=int)
            if identity not in (1, 2):
                return {'error':'Invalid fixture account'}, 400
            user = credential_user(identity)
            session.clear()
            session.update(seed_session(user))
            return redirect('/editor/Fixture/')
        app.add_url_rule('/__fixture_login', endpoint='fixture_login', view_func=login)
        def relay_login():
            user = credential_user(2)
            session.clear()
            session.update(seed_session(user))
            return redirect('/editor/RelayFixture/')
        app.add_url_rule('/__fixture_relay_login', endpoint='fixture_relay_login', view_func=relay_login)
        def relay_case():
            from scriptneko.services.edits import Actor
            folder = 'RelayFixture'
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1, {'folder':folder,'name':folder,'templates':['fixture']})
                for key in ['a.json', "Bob's.json"]:
                    runtime.editing.import_units(Actor(1),*FixtureData(runtime.paths.database).document(folder, key),[{'unit_id':str(i),'source_text':f'{key} line {i}','order':i} for i in range(2)])
            data().grant(2,folder,1)
            with data().connection() as conn:
                # The inbox is account-wide. Prior workflow tests can notify
                # these same synthetic accounts from other projects.
                conn.execute('DELETE FROM translator_editor_notifications WHERE user_id IN (1,2)')
            return {'fixture':True,'entries':runtime.editing.entries(*FixtureData(runtime.paths.database).document(folder, "Bob's.json"))}
        app.add_url_rule('/__fixture_relay', endpoint='fixture_relay', view_func=relay_case, methods=['POST'])
        app.add_url_rule('/__fixture_health', endpoint='fixture_health', view_func=lambda: {'fixture':True})
        def workflow_receipt():
            """Read-only SQLite evidence for the GUI-created disposable project."""
            import re
            import sqlite3
            from contextlib import closing
            project_id = request.args.get('project_id', '')
            if set(request.args) != {'project_id'} or len(request.args.getlist('project_id')) != 1 or not re.fullmatch(r'[a-f0-9]{32}', project_id):
                return {'error':'Expected one canonical disposable project ID'}, 400
            with closing(sqlite3.connect(runtime.paths.database.as_uri()+'?mode=ro', uri=True)) as conn:
                conn.row_factory = sqlite3.Row
                project = conn.execute('SELECT folder,metadata FROM projects WHERE id=?', (project_id,)).fetchone()
                metadata = json.loads(project['metadata'] or '{}') if project else {}
                if not isinstance(metadata, dict) or not isinstance(metadata.get('name'), str) or not re.fullmatch(r'Five-account GUI work (chromium|firefox|webkit)-[a-z0-9]+', metadata['name']):
                    return {'error':'Expected the disposable GUI scenario'}, 400
                entries = [dict(row) for row in conn.execute('''SELECT e.id,e.unit_id,e.source_text,e.target_text,e.revision,
                    e.last_edited_by,d.file_key FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
                    WHERE d.project_id=? ORDER BY d.file_key,e.unit_order''', (project_id,))]
                expected_sources = {(f'chapter-{letter}.json', f'c{chapter}-{index}', f'Chapter {chapter} dialogue {index}')
                                    for chapter, letter in enumerate('ab') for index in range(20)}
                documents = {row[0] for row in conn.execute('SELECT file_key FROM documents WHERE project_id=?', (project_id,))}
                if documents != {'chapter-a.json','chapter-b.json'} or len(entries) != 40 or {(row['file_key'],row['unit_id'],row['source_text']) for row in entries} != expected_sources:
                    return {'error':'Expected the disposable GUI sources'}, 400
                history = conn.execute('''SELECT COUNT(*) FROM translator_editor_history h
                    JOIN translator_editor_entries e ON e.id=h.entry_id JOIN documents d ON d.id=e.document_id
                    WHERE d.project_id=?''', (project_id,)).fetchone()[0]
                comments = conn.execute('''SELECT COUNT(*) FROM translator_comments c
                    JOIN translator_editor_entries e ON e.id=c.entry_id JOIN documents d ON d.id=e.document_id
                    WHERE d.project_id=?''', (project_id,)).fetchone()[0]
                tasks = conn.execute('SELECT COUNT(*) FROM translator_tasks WHERE project_id=?', (project_id,)).fetchone()[0]
                replies = conn.execute('''SELECT COUNT(*) FROM translator_task_comments c
                    JOIN translator_tasks t ON t.id=c.task_id WHERE t.project_id=?''', (project_id,)).fetchone()[0]
                memory = conn.execute('SELECT COUNT(*) FROM translator_translation_memory WHERE project_id=?',
                                      (project_id,)).fetchone()[0]
                return {'fixture':True,'entries':entries,'history':history,'comments':comments,'tasks':tasks,
                        'task_replies':replies,'memory':memory,
                        'quick_check':[row[0] for row in conn.execute('PRAGMA quick_check')],
                        'foreign_key_violations':len(conn.execute('PRAGMA foreign_key_check').fetchall())}
        app.add_url_rule('/__fixture_workflow_receipt', endpoint='fixture_workflow_receipt', view_func=workflow_receipt)
        access_policy.ADMIN.add('fixture_workflow_receipt')
        def relocate_retired():
            # Synthetic relocation for stale-command identity tests. The public
            # API deliberately reserves historical folders and has no rename.
            project_id = request.get_json()['project_id']
            with runtime.project_work(write=True) as work:
                state = work.projects.retirement_state(project_id)
                if not state or not state['retired'] or (runtime.paths.projects / state['folder']).exists():
                    return {'error': 'Expected removed, retired fixture'}, 409
                location = 'retired-' + project_id
                work.connection.execute('UPDATE projects SET folder=?,storage_key=? WHERE id=?',
                                        (location, location, project_id))
                work.commit()
            return {'fixture': True}
        app.add_url_rule('/__fixture_relocate_retired', endpoint='fixture_relocate_retired',
                         view_func=relocate_retired, methods=['POST'])
        access_policy.ADMIN.add('fixture_relocate_retired')
        edit_outages = set()
        def edit_outage():
            body = request.get_json()
            entry = int(body['entry_id'])
            (edit_outages.add if body['enabled'] else edit_outages.discard)(entry)
            return {'fixture':True}
        app.add_url_rule('/__fixture_edit_outage', endpoint='fixture_edit_outage', view_func=edit_outage, methods=['POST'])
        access_policy.ADMIN.add('fixture_edit_outage')
        @app.before_request
        def reject_fixture_edit():
            # Browser unload keepalive may bypass Playwright routing/offline.
            # Keep the failure at the actual server until recovery is asserted.
            if request.method == 'PATCH' and '/documents/' in request.path and '/entries/' in request.path:
                entry = request.path.rsplit('/', 1)[-1]
                if entry.isdigit() and int(entry) in edit_outages:
                    return {'success':False, 'code':'unavailable', 'error':'Fixture edit outage'}, 503
        def diagnostics_case():
            from logging.handlers import RotatingFileHandler
            identity=uuid4().hex
            key='history-'+identity+'.json'
            for filename in (key, 'old.json', 'new.json'):
                (runtime.paths.projects / 'Fixture' / filename).write_text(
                    '{"entries":[{"id":"diagnostic-fixture","text":"Synthetic history source"}]}', encoding='utf-8')
            with runtime.edit_work(write=True) as work:
                project_id=work.connection.execute("SELECT id FROM projects WHERE folder='Fixture'").fetchone()[0]
                seed_job(work.connection, '''INSERT INTO translation_jobs
                    (id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,state,error_message,created_at,updated_at)
                    VALUES (?,'Fixture',?,?,1,'PRIVATE_PROVIDER','hash','{}','completed','PRIVATE_ERROR',1,1)''',(identity,key,project_id))
                work.connection.execute("INSERT INTO translation_batches (id,job_id,position,snapshot,state,operation_id,unit_count) VALUES (?,?,0,'{}','applied',?,1)",(identity,identity,identity))
                work.connection.executemany('''INSERT INTO translation_attempts (id,batch_id,number,state,started_at)
                    VALUES (?,?,?,?,100)''',[(identity+f'-{i:04}',identity,i+1,('received','failed','uncertain','dispatched')[i%4]) for i in range(124)])
                work.commit()
            if not runtime.loggers:
                for logger,path in [(runtime.api_logger,runtime.paths.api_log),(runtime.error_logger,runtime.paths.error_log)]:
                    handler=RotatingFileHandler(path,maxBytes=100000,backupCount=1,encoding='utf-8')
                    logger.addHandler(handler);runtime.loggers.append((logger,handler))
            for logger,handler in runtime.loggers:
                handler.acquire()
                try:handler.stream.write('synthetic-diagnostic\n');handler.flush()
                finally:handler.release()
            return {'file_key':'Fixture/'+key,'project_id':project_id}
        app.add_url_rule('/__fixture_diagnostics',endpoint='fixture_diagnostics',view_func=diagnostics_case,methods=['POST'])
        def query_pages_case():
            folder='PagingFixture'
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1,{'folder':folder,'name':folder,'templates':['fixture']})
                with data().connection() as conn:
                    for i in range(5105):
                        insert_entry(conn, folder, 'many.json', unit_id=str(i),
                                     source_text='Longpaged source ' + str(i), unit_order=i)
            return {'fixture':True}
        app.add_url_rule('/__fixture_query_pages',endpoint='fixture_query_pages',view_func=query_pages_case,methods=['POST'])

        def export_case():
            from scriptneko.services.edits import Actor
            folder='ExportFixture'
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1,{'folder':folder,'name':folder,'templates':['fixture']})
                source=runtime.paths.projects/folder/'dialogue.json'
                source.write_text(json.dumps({'entries':[{'id':'one','text':'Export source'}]}))
                runtime.editing.import_units(Actor(1),*FixtureData(runtime.paths.database).document(folder, 'dialogue.json'),[
                    {'unit_id':'one','source_text':'Export source','target_text':'Export translation'}])
                output=runtime.paths.projects/folder/'output'
                output.mkdir()
                (output/'dialogue.json').write_text('stale projection')
                (output/'raw.txt').write_text('Raw fixture')
            return {'fixture':True}
        app.add_url_rule('/__fixture_export', endpoint='fixture_export', view_func=export_case, methods=['POST'])
        def guest_case():
            from scriptneko.services.edits import Actor
            folder = 'GuestFixture'
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1, {'folder': folder, 'name': 'Guest <literal> project', 'templates': ['fixture']})
                (runtime.paths.projects / folder / 'a.json').write_text(json.dumps({'entries': [{'id': '1', 'text': 'Hello guest'}]}))
                runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, 'a.json'), [{'unit_id': '1', 'source_text': 'Hello guest', 'order': 0}])
            set_guest_policy(folder, password='fixture-guest-password')
            set_guest_policy(folder, allow_guest_edit=True)
            set_guest_policy(folder, download_allow_user=True, download_allow_guest=False)
            return {'fixture': True}
        app.add_url_rule('/__fixture_guest', endpoint='fixture_guest', view_func=guest_case, methods=['POST'])
        def avatar_case():
            from scriptneko.services.edits import Actor
            import re
            body = request.get_json(silent=True) or {}
            if not isinstance(body, dict) or set(body) - {'folder'}:
                return {'error': 'Unsupported avatar fixture'}, 400
            folder = body.get('folder', 'AvatarFixture')
            if folder != 'AvatarFixture' and (not isinstance(folder, str) or not re.fullmatch(r'AvatarFixture-[a-f0-9]{32}', folder)):
                return {'error': 'Unsupported avatar fixture folder'}, 400
            recipe = runtime.recipes.get(1, 'fixture')
            if recipe['template']['config']['mapping'].get('speaker', {}).get('pointer') != '/speaker':
                source_format = recipe['template']
                source_format['config']['mapping']['speaker'] = {'pointer': '/speaker'}
                runtime.recipes.execute(1, dict(operation_id=uuid4().hex, revision=recipe['revision'], recipe=source_format))
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1, {'folder':folder,'name':folder,'templates':['fixture']})
                units = [
                    {'unit_id':str(i),'source_text':'Hello','speaker':name,'order':i}
                    for i,name in enumerate(['Bob\'s "<literal>"', '日本語', 'Other ' + 'long speaker name ' * 12])]
                (runtime.paths.projects / folder / 'a.json').write_text(json.dumps({'entries': [
                    dict(id=unit['unit_id'], text=unit['source_text'], speaker=unit['speaker']) for unit in units
                ]}, ensure_ascii=False), encoding='utf-8')
                runtime.editing.import_units(Actor(1),*FixtureData(runtime.paths.database).document(folder, 'a.json'),units)
            data().grant(2,folder,1)
            return {'fixture':True}
        app.add_url_rule('/__fixture_avatars', endpoint='fixture_avatars', view_func=avatar_case, methods=['POST'])
        def import_case():
            from scriptneko.services.edits import Actor
            count = (request.get_json(silent=True) or {}).get('count', 1)
            if type(count) is not int or count not in (1, 26, 1001):
                return {'error': 'Unsupported fixture size'}, 400
            def entries(text):
                return [{'id': 'fixture-import' if index == 0 else f'fixture-import-{index}',
                         'text': (text if index == 0 else f'{text} {index}') + (' · Zażółć gęślą 日本語 ' * 8 if count == 1001 else '')} for index in range(count)]
            folder = {1: 'Fixture', 26: 'ImportPages', 1001: 'ImportLarge'}[count]
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1, {'folder': folder, 'name': folder, 'templates': ['fixture']})
            file_key = 'import-case.json' if count == 1 else 'import-pages.json'
            source = runtime.paths.projects / folder / file_key
            source.write_text(json.dumps({'entries': entries('Original source')}, ensure_ascii=False), encoding='utf-8')
            plan = runtime.transfers.preview(Actor(user_id=1),runtime.projects.get(1, fixture_project_id(runtime, folder))['id'],{'source_key':file_key}, include_reviewed=True)
            if plan['id']:
                runtime.transfers.apply(Actor(user_id=1),plan['project_id'],plan['id'],{change['key']:'import' for change in plan['changes']})
            source.write_text(json.dumps({'entries': entries('Changed source')}, ensure_ascii=False), encoding='utf-8')
            return {'fixture':True, 'source_bytes':source.stat().st_size}
        app.add_url_rule('/__fixture_import_case', endpoint='fixture_import_case', view_func=import_case, methods=['POST'])
        def uncertain_job():
            from unittest.mock import patch
            import re
            name = (request.get_json(silent=True) or {}).get('name', 'job-case')
            if not re.fullmatch('[a-z0-9-]{1,64}', name):
                return {'error':'Invalid fixture name'},400
            source = runtime.paths.projects / ('Fixture/'+name+'.json')
            source.write_text(json.dumps({'entries': [{'id': 'job-fixture', 'text': 'Synthetic job'}]}))
            FixtureData(runtime.paths.database).document('Fixture', name+'.json')
            job = runtime.jobs.create_file(*fixture_source(runtime, source), {}, 'fixture', 1)
            with patch.object(runtime.jobs, 'execute', side_effect=TimeoutError('synthetic')):
                return runtime.jobs.run_once(job['id'])
        app.add_url_rule('/__fixture_uncertain_job', endpoint='fixture_uncertain_job', view_func=uncertain_job, methods=['POST'])
        def submission_source():
            import re
            name = (request.get_json(silent=True) or {}).get('name')
            if not isinstance(name, str) or not re.fullmatch('submission-[a-z-]{1,48}', name):
                return {'error':'Invalid fixture name'},400
            source = runtime.paths.projects / ('Fixture/'+name+'.json')
            source.write_text(json.dumps({'entries':[{'id':'submission-unit','text':'Synthetic submission'}]}))
            return {'success':True,'key':'Fixture/'+name+'.json'}
        app.add_url_rule('/__fixture_submission_source', endpoint='fixture_submission_source', view_func=submission_source, methods=['POST'])
        access_policy.ADMIN.add('fixture_submission_source')
        from workflow_fixture import seed_pipeline, seed_assignment
        def query_case(folder='QueryFixture'):
            from scriptneko.services.edits import Actor
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1, {'folder': folder, 'name': folder, 'templates': ['fixture']})
                for file_key, units in {
                    'a.json': [('a0', 'Alpha first', ''), ('a1', 'Alpha second', 'Target only')],
                    "Bob's.json": [('b0', 'Beta first', '😀😀'), ('b1', 'Beta second', 'Long translation')],
                    'pages.json': [(f'p{i}', f'Paged source {i}', '') for i in range(25)]
                }.items():
                    runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, file_key),
                        [{'unit_id': uid, 'source_text': text, 'target_text': target, 'order': i}
                         for i, (uid, text, target) in enumerate(units)])
                    with data().connection() as conn:
                        _, document_id = FixtureData(runtime.paths.database).document(folder, file_key)
                        conn.executemany('UPDATE translator_editor_entries SET target_text=? WHERE document_id=? AND unit_id=?',
                                         [(target, document_id, uid) for uid, _, target in units])
                entries = {row['unit_id']: row for row in runtime.editing.entries(FixtureData(runtime.paths.database).project_id(folder))}
                runtime.discussion.add(Actor(1), entries['a1']['project_id'], entries['a1']['id'], {'text':'Comment A','operation_id':uuid4().hex})
                runtime.discussion.add(Actor(1), entries['b1']['project_id'], entries['b1']['id'], {'text':'Comment B','operation_id':uuid4().hex})
                seed_pipeline(folder, 'a.json', 'translated', 1)
                seed_pipeline(folder, "Bob's.json", 'edited', 1)
                seed_assignment(folder, 'a.json', 1, 1)
            return {'fixture': True}
        app.add_url_rule('/__fixture_queries', endpoint='fixture_queries', view_func=query_case, methods=['POST'])
        def ai_case():
            from scriptneko.services.edits import Actor
            folder = 'AiFixture' + uuid4().hex[:8]
            plugins = runtime.config.get('PLUGINS', {})
            runtime.config.update({'PLUGINS': plugins | {'phrasebook': {'enabled': True}}})
            runtime.projects.create(1, {'folder':folder, 'name':folder, 'templates':['fixture'], 'engine':'phrasebook'})
            units = [{'unit_id':'one','source_text':'Hello','order':0}, {'unit_id':'two','source_text':'Goodbye','order':1}]
            (runtime.paths.projects/folder/'a.json').write_text(json.dumps({'entries':[{'id':r['unit_id'],'text':r['source_text']} for r in units]}))
            runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, 'a.json'), units)
            return {'folder':folder}
        app.add_url_rule('/__fixture_ai', endpoint='fixture_ai', view_func=ai_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_ai')
        def hook_case():
            folder = 'HookFixture' + uuid4().hex[:8]
            query_case(folder)
            return {'folder':folder}
        app.add_url_rule('/__fixture_hook', endpoint='fixture_hook', view_func=hook_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_hook')
        def tasks_list_case():
            folder = 'TasksListFixture' + uuid4().hex[:8]
            runtime.projects.create(1, {'folder':folder, 'name':folder, 'templates':['fixture']})
            categories = ['typo', 'code', 'story', 'ingame', 'other']
            with data().connection() as conn:
                project_id = data().project_id(folder)
                for i in range(1205):
                    insert_task(conn, project_id,
                                title=('日本語 <literal> & ' + 'LongTitle' * 25) if i == 1204 else f'Task {i:04}',
                                body='needle only body <literal>' if i == 0 else f'BodyGroup {i % 7}',
                                status=['todo', 'in_progress', 'resolved'][i % 3], category=categories[i % 5],
                                assign_everyone=1, created_by=1)
                rows = [dict(row) for row in conn.execute("SELECT * FROM translator_tasks WHERE project_id=? ORDER BY (status='resolved'),created_at DESC,id DESC", (project_id,))]
            return {'folder':folder, 'count':1205, 'tasks':rows}
        app.add_url_rule('/__fixture_tasks_list', endpoint='fixture_tasks_list', view_func=tasks_list_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_tasks_list')
        def task_replies_case():
            folder = 'TaskRepliesFixture' + uuid4().hex[:8]
            runtime.projects.create(1, {'folder':folder, 'name':folder, 'templates':['fixture']})
            with data().connection() as conn:
                task = insert_task(conn, data().project_id(folder), title='Long discussion <literal>',
                                   body='Description <literal> #999999\n' + '長い説明' * 20000, created_by=1).lastrowid
                conn.executemany('INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,1,?)',
                                 [(task, f'Reply {i:04} <literal> ' + ('x'*9000 if i in (0,202) else 'text')) for i in range(203)])
                ids = [row[0] for row in conn.execute('SELECT id FROM translator_task_comments WHERE task_id=? ORDER BY id',(task,))]
            return {'folder':folder, 'task_id':task, 'ids':ids}
        app.add_url_rule('/__fixture_task_replies', endpoint='fixture_task_replies', view_func=task_replies_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_task_replies')
        def comment_pages_case():
            from datetime import datetime, timedelta, timezone
            from scriptneko.services.edits import Actor
            folder = 'CommentPagesFixture' + uuid4().hex[:8]
            project = runtime.projects.create(1, {'folder':folder, 'name':folder, 'templates':['fixture']})
            runtime.projects.assign(1, project['id'], 2)
            runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, 'a.json'), [{'unit_id':str(i+1),'source_text':f'Dialogue {i+1}','order':i} for i in range(2)])
            entries = runtime.editing.entries(*FixtureData(runtime.paths.database).document(folder, 'a.json'))
            with data().connection() as conn:
                conn.executemany("INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,?)",
                                 [(entries[0]['id'],f'Comment {i:04} <literal> @all #2 ' + ('x'*9000 if i == 202 else 'text')) for i in range(203)])
                ids=[row[0] for row in conn.execute("SELECT id FROM translator_comments WHERE kind='editor' AND entry_id=? ORDER BY id",(entries[0]['id'],))]
            return {'folder':folder, 'entries':entries, 'ids':ids, 'legacy_seen':(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()}
        app.add_url_rule('/__fixture_comment_pages', endpoint='fixture_comment_pages', view_func=comment_pages_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_comment_pages')
        def review_comment_pages_case():
            from scriptneko.services.edits import Actor
            folder = 'ReviewPagesFixture' + uuid4().hex[:8]
            runtime.projects.create(1, {'folder':folder, 'name':folder, 'templates':['fixture']})
            path = runtime.paths.projects / folder / 'a.json'
            path.write_text(json.dumps({'entries':[{'id':'1','text':'First'}, {'id':'2','text':'Second'}]}), encoding='utf-8')
            runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, 'a.json'), [{'unit_id':str(i+1),'source_text':text,'order':i} for i,text in enumerate(['First','Second'])])
            _, document_id = FixtureData(runtime.paths.database).document(folder, 'a.json')
            with data().connection() as conn:
                ids = [conn.execute("INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review',?,?,1,?)",
                                    (document_id, '1', f'Review {i:04} <literal> ' + ('x'*9000 if i in (0,202) else 'text'))).lastrowid for i in range(203)]
            return {'folder':folder, 'ids':ids}
        app.add_url_rule('/__fixture_review_comment_pages', endpoint='fixture_review_comment_pages', view_func=review_comment_pages_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_review_comment_pages')
        def task_notifications_case():
            from scriptneko.services.edits import Actor
            projects = []
            for prefix in ('NotifyHere', "Notify Other's "):
                folder = prefix + uuid4().hex[:8]
                project = runtime.projects.create(1, {'folder':folder, 'name':folder, 'templates':['fixture']})
                runtime.projects.assign(1, project['id'], 2)
                if prefix == 'NotifyHere':
                    runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, "Bob's.json"), [{'unit_id':'one','source_text':'Notification target','order':0}])
                projects.append({'id':project['id'], 'folder':folder, 'entries':runtime.editing.entries(FixtureData(runtime.paths.database).project_id(folder))})
            return {'projects':projects}
        app.add_url_rule('/__fixture_task_notifications', endpoint='fixture_task_notifications', view_func=task_notifications_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_task_notifications')
        def review_case():
            options = request.get_json(silent=True) or {}
            count = options.get('count', 2)
            if type(count) is not int or not 2 <= count <= 1002:
                return {'success':False},400
            folder = 'ReviewFixture' + uuid4().hex[:8]
            runtime.projects.create(1, {'folder':folder, 'name':folder, 'templates':['fixture']})
            for name in ('a.json', 'b.json'):
                (runtime.paths.projects/folder/name).write_text(json.dumps({'entries':[
                    {'id':'one','text':name+' first'}, {'id':'two','text':name+' second'}]+[{'id':str(i),'text':name+' '+str(i)} for i in range(2,count)]}), encoding='utf-8')
            if options.get('mobile'):
                filename = "日本語 Bob's " + 'long-filename-' * 9 + '.json'
                (runtime.paths.projects/folder/filename).write_text(json.dumps({'entries':[
                    {'id':'long-key-' * 8,'text':'Source <literal> ' + 'word ' * 45},
                    {'id':'two','text':'Second source'}]}), encoding='utf-8')
                return {'folder':folder, 'filename':filename}
            return {'folder':folder}
        app.add_url_rule('/__fixture_review',endpoint='fixture_review',view_func=review_case,methods=['POST'])
        def translator_list_case():
            folder = 'ListFixture'
            empty = 'EmptyListFixture'
            keys = [f'chapter-{i:03}/scene.json' for i in range(160)]
            keys.append("日本語 & Bob's/" + 'long-name-' * 8 + '.json')
            if runtime.templates.get_project(fixture_project_id(runtime, folder)):
                return {'folder':folder, 'empty':empty, 'keys':keys,
                        'project_id':fixture_project_id(runtime,folder),'empty_project_id':fixture_project_id(runtime,empty)}
            for name in (folder, empty):
                runtime.projects.create(1, {'folder':name, 'name':name, 'templates':['fixture']})
            for key in keys:
                source = runtime.paths.projects / folder / key
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text(json.dumps({'entries':[{'id':'one', 'text':key}]}), encoding='utf-8')
            (runtime.paths.projects / empty / 'empty-subdirectory').mkdir()
            return {'folder':folder, 'empty':empty, 'keys':keys,
                    'project_id':fixture_project_id(runtime,folder),'empty_project_id':fixture_project_id(runtime,empty)}
        app.add_url_rule('/__fixture_translator_list', endpoint='fixture_translator_list', view_func=translator_list_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_translator_list')
        def dashboard_list_case():
            folders = [f'DashboardList{i:03}' for i in range(101)]
            long_name = "日本語 Bob's <literal> & " + 'LongName' * 22
            for i, folder in enumerate(folders):
                if runtime.templates.get_project(fixture_project_id(runtime, folder)):
                    continue
                runtime.projects.create(1, {'folder':folder, 'name':long_name if i == 100 else f'Collection {i:03}', 'templates':['fixture'], 'status':'paused'})
                (runtime.paths.projects / folder / 'a.json').write_text(
                    '{"entries":[{"id":"one","text":"Synthetic dashboard source"}]}', encoding='utf-8')
            return {'folders':folders, 'name':long_name}
        app.add_url_rule('/__fixture_dashboard_list', endpoint='fixture_dashboard_list', view_func=dashboard_list_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_dashboard_list')
        from threading import Lock
        scale_receipt = None
        scale_failure = None
        scale_seed_lock = Lock()
        def dashboard_scale_case():
            nonlocal scale_receipt, scale_failure
            # A cancelled HTTP observation does not cancel the seed thread.
            # Later cases join that seed instead of duplicating partial folders.
            with scale_seed_lock:
                if scale_receipt is not None:
                    return scale_receipt
                if scale_failure is not None:
                    return {'success': False, 'error': scale_failure}, 503
                import time
                started = time.perf_counter()
                projects, files = 2000, 3000
                try:
                    for index in range(projects):
                        folder = f'Scale{index:05}'
                        runtime.projects.create(1, {'folder': folder, 'name': folder, 'templates': ['fixture'], 'status': 'paused'})
                        (runtime.paths.projects / folder / 'a.json').write_text(
                            '{"entries":[{"id":"one","text":"Synthetic scale project"}]}', encoding='utf-8')
                    large = runtime.projects.create(1, {'folder': 'LargeScale', 'name': 'LargeScale',
                                                      'templates': ['fixture'], 'status': 'paused'})
                    for number in range(files):
                        (runtime.paths.projects / 'LargeScale' / f'file{number:05}.json').write_text(
                            json.dumps({'entries': [{'id': 'one', 'text': f'Synthetic scale file {number}'}]}), encoding='utf-8')
                    scale_receipt = {'fixture': True, 'projects': projects, 'files': files,
                                     'large_project_id': large['id'], 'seed_seconds': time.perf_counter() - started}
                    return scale_receipt
                except Exception:
                    scale_failure = 'Synthetic scale seed failed after partial creation; restart its isolated fixture.'
                    raise
        app.add_url_rule('/__fixture_dashboard_scale', endpoint='fixture_dashboard_scale', view_func=dashboard_scale_case, methods=['POST'])
        access_policy.ADMIN.add('fixture_dashboard_scale')
        def batch_case():
            from uuid import uuid4
            from scriptneko.services.edits import Actor
            folder='BatchFixture'+uuid4().hex[:8]
            runtime.projects.create(1,{'folder':folder,'name':folder,'templates':['fixture']})
            for key in ['a.json','b.json']:
                matching = (request.get_json(silent=True) or {}).get('scenario') == 'matching'
                targets = ['Cat cat scatter', 'Cat. cat?', '[Cat]', 'Zażółć Cat', 'untouched', ''] if matching else [f'Cat target {i}' for i in range(2)]
                runtime.editing.import_units(Actor(1),*FixtureData(runtime.paths.database).document(folder, key),[
                    {'unit_id':str(i),'source_text':f'{key} source {i}','target_text':target,'order':i} for i,target in enumerate(targets)])
            return {'folder':folder}
        app.add_url_rule('/__fixture_batch',endpoint='fixture_batch',view_func=batch_case,methods=['POST'])
        def workflow_case():
            from scriptneko.services.edits import Actor
            folder = 'WorkflowFixture'
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1, {'folder': folder, 'name': folder, 'templates': ['fixture']})
                for name, role in [('Workflow translator','translator'), ('Workflow proofreader','proofreader'), ('Workflow editor','editor'), ('Workflow inactive','translator')]:
                    user_id = data().user(name, 'synthetic-password', 'translator', 1)
                    data().grant(user_id, folder, 1)
                    data().seed_global_roles(user_id, [role])
                    if name.endswith('inactive'):
                        data().active(user_id, False)
                for key in ['a.json', "Bob's.json"]:
                    runtime.editing.import_units(Actor(1), *FixtureData(runtime.paths.database).document(folder, key),
                        [{'unit_id':str(i),'source_text':f'{key} line {i}','order':i} for i in range(2)])
            for key in ['a.json', "Bob's.json"]:
                seed_pipeline(folder, key, 'untranslated', 1)
                seed_assignment(folder, key, None)
            with data().connection() as conn:
                conn.execute("UPDATE translator_editor_entries SET entry_status='untranslated' WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)", (FixtureData(runtime.paths.database).project_id(folder),))
            return {'fixture':True}
        app.add_url_rule('/__fixture_workflow', endpoint='fixture_workflow', view_func=workflow_case, methods=['POST'])
        def stats_case():
            from scriptneko.services.edits import Actor
            folder='StatsFixture'
            if not runtime.templates.get_project(fixture_project_id(runtime, folder)):
                runtime.projects.create(1,{'folder':folder,'name':folder,'templates':['fixture']})
                runtime.projects.create(1,{'folder':'StatsEmpty','name':'StatsEmpty','templates':['fixture']})
                for number in range(12):
                    key=f"Bob's {number:02}.json"
                    runtime.editing.import_units(Actor(1),*FixtureData(runtime.paths.database).document(folder, key),[{'unit_id':str(i),'source_text':'One two 😀','order':i} for i in range(100)])
                    seed_pipeline(folder,key,'approved' if number<3 else 'translated',1)
                for number in range(20):seed_pipeline(folder,f'missing{number}.json','approved',1)
                with data().connection() as conn:
                    project_id = FixtureData(runtime.paths.database).project_id(folder)
                    conn.execute("UPDATE translator_editor_entries SET target_text=CASE WHEN unit_order%2=0 THEN 'Raz dwa 😀' ELSE '' END, speaker=?, entry_status=CASE unit_order%4 WHEN 0 THEN 'untranslated' WHEN 1 THEN 'translated' WHEN 2 THEN 'edited' ELSE 'approved' END WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)",("Bob's <literal>",project_id))
                    entry=conn.execute('SELECT id FROM translator_editor_entries WHERE document_id IN (SELECT id FROM documents WHERE project_id=?) LIMIT 1',(project_id,)).fetchone()[0]
                    conn.executemany('INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text) VALUES (?,?,?,?)',[(entry,1 if i<20 else 2,'','Synthetic') for i in range(30)])
            set_project_features(folder, stats_public=False)
            return {'fixture':True}
        app.add_url_rule('/__fixture_stats',endpoint='fixture_stats',view_func=stats_case,methods=['POST'])
        access_policy.PUBLIC.update({'fixture_diagnostics','fixture_login','fixture_health','fixture_query_pages', 'fixture_export','fixture_import_case','fixture_uncertain_job','fixture_queries','fixture_workflow','fixture_batch', 'fixture_review','fixture_relay','fixture_relay_login','fixture_stats','fixture_avatars','fixture_guest'})
        # Production startup also owns periodic edit delivery. Without it, a
        # >100-event fixture leaves later live edits queued until another write.
        # Run this receiver only; jobs/scans/providers remain unstarted.
        from ui_edit_delivery import start_edit_delivery
        start_edit_delivery(runtime)
        app.run(host='127.0.0.1', port=args.port, use_reloader=False, threaded=True)


if __name__ == '__main__':
    main()
