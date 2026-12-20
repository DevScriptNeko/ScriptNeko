"""Offline installation receipt on synthetic data; requires a NEW workspace.

Runs the real project/job/edit/export services and paired backup/upgrade/restore.
The only provider is the SDK Workbench example. No paid API or tunnel is used.
"""
import argparse
import json
from pathlib import Path
import secrets
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'src'), str(ROOT)]
from scriptneko import create_app
from scriptneko.bootstrap.recovery import create_backup, prepare_upgrade, restore_backup
from scriptneko.services.edits import Actor
from source_snapshot import source_files
from bootstrap_admin import bootstrap
from installation import validate_candidate


def smoke(workspace):
    workspace = Path(workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=False)
    data = workspace / 'data'
    (data / 'game_templates').mkdir(parents=True)
    plugin_root = workspace / 'plugins'
    shutil.copytree(ROOT / 'examples/plugins/workbench', plugin_root / 'workbench',
                    ignore=shutil.ignore_patterns('__pycache__'))
    (data / 'config.json').write_text(json.dumps({'PLUGINS': {'gemini': {'enabled': False}, 'workbench': {'enabled': True,
        'settings_version': 1, 'settings': {'prefix': 'DEMO: ', 'max_characters': 100000}}},
        'UI_TEMPLATE': 'plum'}), encoding='utf-8')
    (data / 'game_templates/smoke.json').write_text(json.dumps({'schema_version': 2, 'name': 'smoke', 'description': 'Synthetic',
        'file_extension': '.json', 'template_type': 'json',
        'config': {'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}}}), encoding='utf-8')
    uid = bootstrap('smoke-admin', secrets.token_urlsafe(24), data)
    app = create_app(data, environ={}, plugin_root=plugin_root, appearance_root=ROOT / 'examples/themes')
    runtime = app.extensions['scriptneko']
    try:
        with runtime.context():
            project = runtime.projects.create(uid, {'name': 'Synthetic', 'folder': 'Synthetic', 'engine': 'workbench',
                                                    'templates': ['smoke']})
            source = data / 'projects/Synthetic/dialogue.json'
            source.write_text(json.dumps({'entries': [{'id': '1', 'text': 'Hello'}]}), encoding='utf-8')
            job = runtime.jobs.create_file(project['id'], 'dialogue.json', runtime.config.get_all(), 'smoke', uid)
            for _ in range(10):
                result = runtime.jobs.run_once(job['id'])
                if result and result['state'] == 'completed':
                    break
            else:
                raise AssertionError('Offline provider did not complete')
            entry = runtime.editing.entries(project['id'], job['document_id'])[0]
            assert entry['target_text'].startswith('DEMO: ')
            runtime.edits.update_entry(Actor(user_id=uid),entry['project_id'],entry['document_id'],entry['id'],
                {'expected_revision':entry['revision'],'operation_id':'smoke-manual-edit-1','changes':{'target_text':'Ręczna poprawka'}})
            artifact = runtime.edit_exporter.artifact(project['id'], job['document_id'])
            assert json.loads(artifact['bytes'])['entries'][0]['text'] == 'Ręczna poprawka'
            identity = {'server_id': runtime.server_id, 'project_id': project['id'],
                        'actor_id': uid}
            from scriptneko.desktop.preferences import Preferences
            prefs = Preferences(identity, root=data)
            # Preserve a real client-owned preference file without loading Tk.
            prefs.save({'native_theme': 'plum', 'background_opacity': 75})
            prefs_relative = prefs.path.relative_to(data)
    finally:
        runtime.close()
    code = {p.relative_to(ROOT).as_posix(): p for p in source_files(ROOT)}
    for name, tree in [('plugins/workbench', plugin_root / 'workbench'), ('appearance/plum', ROOT / 'examples/themes/plum')]:
        code.update({name + '/' + p.relative_to(tree).as_posix(): p for p in tree.rglob('*')
                     if p.is_file() and '__pycache__' not in p.parts})
    archive = workspace / 'recovery.zip'
    create_backup(data, archive, code_files=code, version='smoke')
    prepare_upgrade(archive, workspace / 'upgraded', code_files=code, validate=validate_candidate)
    restore_backup(archive, workspace / 'restored')
    for target in ('upgraded', 'restored'):
        copied = workspace / target / 'data'
        for relative in ('installation-id', str(prefs_relative)):
            assert (data / relative).read_bytes() == (copied / relative).read_bytes()
        settings = json.loads((copied / 'config.json').read_text(encoding='utf-8'))
        assert settings['UI_TEMPLATE'] == 'plum'
        assert settings['PLUGINS']['workbench']['enabled'] is True
        assert settings['PLUGINS']['workbench']['settings']['prefix'] == 'DEMO: '
        assert (copied / 'projects/Synthetic/output/dialogue.json').read_bytes() == (data / 'projects/Synthetic/output/dialogue.json').read_bytes()
    return {'project': 'ok', 'offline_provider': 'ok', 'edit': 'ok', 'export': 'ok',
            'backup': 'ok', 'upgrade': 'ok', 'restore': 'ok', 'preferences': 'ok'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    print(json.dumps(smoke(parser.parse_args().workspace)))
