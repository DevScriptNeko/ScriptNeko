"""Disposable XSS audit data; private routes are never installed by production."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from flask import request, session, redirect
import access_policy
from test_plugin_app import application_fixture, credential_user, seed_session, data
from fixture_data import context_snapshot, insert_task
from edit_preview import external_plugins, external_themes
from scriptneko.services.edits import Actor


def payload(name):
    return '<img src=x onerror="window.__auditExecuted.push(\'' + name + '\')">'


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--port', type=int, required=True)
    args = parser.parse_args()
    with external_plugins() as plugins, external_themes() as themes, application_fixture(plugin_root=plugins, appearance_root=themes) as app, tempfile.TemporaryDirectory(prefix='scriptneko-security-locales-') as locales:
        runtime = app.extensions['scriptneko']
        shutil.copytree(runtime.localization.root, locales, dirs_exist_ok=True)
        catalog = json.loads((Path(locales) / 'en.json').read_text(encoding='utf-8'))
        catalog['messages'].update({key: payload(name) for key, name in (
            ('chat.noUsers', 'locale-no-users'), ('chat.loading', 'locale-loading'),
            ('editor.currentlyEditing', 'locale-presence'))})
        (Path(locales) / 'en.json').write_text(json.dumps(catalog), encoding='utf-8')
        runtime.localization.root = Path(locales)
        runtime.localization.snapshot()
        project = data().project_id('Fixture')
        recipe = runtime.recipes.get(1, 'fixture')
        recipe['template']['config']['mapping']['speaker'] = {'pointer': '/speaker'}
        runtime.recipes.execute(1, dict(operation_id=uuid4().hex, revision=recipe['revision'], recipe=recipe['template']))
        speaker = 'Speaker ' + payload('speaker')
        source = 'AuditTerm [tag] {color=value} ' + payload('source') + '</script>'
        target = 'Translation ' + payload('translation')
        rows = [{'unit_id': 'one', 'source_text': source, 'speaker': speaker, 'order': 0},
                {'unit_id': 'two', 'source_text': 'AuditTerm', 'speaker': speaker, 'order': 1}]
        (runtime.paths.projects / 'Fixture/dialogue.json').write_text(json.dumps({'entries': [dict(id=row['unit_id'], text=row['source_text'], speaker=row['speaker']) for row in rows]}), encoding='utf-8')
        runtime.editing.import_units(Actor(1), *data().document('Fixture', 'dialogue.json'), rows)
        entries = runtime.editing.entries(project)
        runtime.projects.assign(1, project, 2, roles=['translator'])
        with data().connection() as conn:
            conn.execute('UPDATE translator_users SET username=? WHERE id=2', ("<svg/onload=__auditExecuted.push('user')>",))
        runtime.edits.update_entry(Actor(2), project, entries[0]['document_id'], entries[0]['id'],
            {'expected_revision': entries[0]['revision'], 'operation_id': uuid4().hex, 'changes': {'target_text': target}})
        runtime.project_configuration.update(1, project, {
            'revision': runtime.project_configuration.read(1, project)['revision'],
            'characters': [dict(id=uuid4().hex, name='Character ' + payload('character'), gender='F', desc='Description ' + payload('description'), aliases=[], speakers=[speaker], external_refs=[])]})
        runtime.glossary.replace(Actor(1), project, {'revision': runtime.glossary.read(Actor(1), project)['revision'],
            'terms': [dict(id='audit-term', term='AuditTerm', translation='Term ' + payload('term'), notes='Notes {x=y} ' + payload('term-notes'))]})
        runtime.discussion.add(Actor(1), project, entries[0]['id'], {'operation_id': uuid4().hex, 'text': 'Comment #1 ' + payload('comment')})
        with data().connection() as conn:
            task = insert_task(conn, project, title='Task ' + payload('task-title'), body='Post #1 ' + payload('task-body'), created_by=2).lastrowid
            conn.execute('INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,?,?)', (task, 2, 'Reply ' + payload('reply')))
            conn.execute('''INSERT INTO task_post_reactions(task_id,user_id,username,reaction,origin) VALUES (?,NULL,?,'👍','historical')''', (task, 'Person ' + payload('reaction')))
            conn.execute('''INSERT INTO translator_editor_notifications (user_id,project_id,target_kind,context_snapshot,message,from_username) VALUES (1,?,'none',?,?,?)''', (project, context_snapshot(conn, project, notification=True), 'Notification ' + payload('notification'), payload('notification-sender')))
        with runtime.project_work(write=True) as work:
            work.projects.patch(project, {'name': 'Project ' + payload('project')}); work.commit()

        def login():
            identity = request.args.get('user', 1, type=int)
            if identity not in (1, 2): return {'error': 'Invalid fixture actor'}, 400
            session.clear(); session.update(seed_session(credential_user(identity)))
            return redirect('/editor/Fixture/')
        app.add_url_rule('/__audit_login', endpoint='audit_login', view_func=login)
        app.add_url_rule('/__audit_health', endpoint='audit_health', view_func=lambda: {'fixture': True})
        app.add_url_rule('/__audit_state', endpoint='audit_state', view_func=lambda: {'project_id': project, 'task_id': task, 'entry_id': entries[0]['id'], 'source': source, 'target': target})
        def consent_preview():
            # Presentation-only fixture: no OAuth grant or live data is created.
            from flask import render_template
            return render_template('@host/mcp-consent.html', consent=dict(
                client_name='Fixture ChatGPT', username='Fixture Admin', requested_write=True,
                request_id='fixture-consent-request', projects_total=1,
                projects=[dict(id=project, name='Fixture project')]))
        app.add_url_rule('/__audit_mcp_consent_preview', endpoint='audit_mcp_consent_preview', view_func=consent_preview)
        access_policy.PUBLIC.update({'audit_login', 'audit_health', 'audit_state', 'audit_mcp_consent_preview'})
        app.run(host='127.0.0.1', port=args.port, threaded=True, use_reloader=False)


if __name__ == '__main__': main()
