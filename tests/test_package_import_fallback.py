"""Transfer a synthetic project with a generated output and no local export log."""
from hashlib import sha256
import json
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import pytest

from scriptneko.services.edits import Actor
from scriptneko.formats.builtins import default_registry
from scriptneko.project_packages.output_provenance import _verified_rows
import test_plugin_app as fixture
from test_project_package_transfers import DeferredExecutor


def _transfer(runtime, project):
    service = runtime.project_packages
    service.executor = worker = DeferredExecutor()
    export = uuid4().hex
    service.export(1, project, {'operation_id': export})
    worker.drain()
    assert service.get(1, export)['status'] == 'completed'
    raw = service.content(1, export)[0].read_bytes()
    upload = uuid4().hex
    service.upload(1, {'operation_id': upload, 'filename': 'directions.zip', 'size': len(raw)})
    service.part(1, upload, 0, raw, sha256(raw).hexdigest())
    service.validate(1, upload)
    worker.drain()
    service.apply(1, upload, {'name': 'Roundtrip'})
    worker.drain()
    operation = service.get(1, upload)
    assert operation['status'] == 'completed', operation
    return operation['result']['project_id']


def test_csv_reconstruction_checks_all_bytes_and_ignores_explicit_targets():
    recipe = dict(template_type='csv', config=dict(id_column=0, text_column=1, gender_column=None))
    entries = {key: dict(id=index, source_text='Old', target_text=target, revision=0)
               for index, (key, target) in enumerate([('a', 'Hi'), ('b', None), ('c', ''), ('d', 'Old')], 1)}
    snapshot = dict(units=[dict(key=key, source='Old', target=None) for key in entries])
    baseline = dict(snapshot=snapshot, output_hash=None)
    raw = b'a;Old\nb;Old\nc;Old\nd;Old\n'
    registry = default_registry()

    def verify(output):
        return _verified_rows(registry, raw, recipe, baseline, sha256(output).hexdigest(), entries, {})

    assert verify(b'a;Hi\nb;Old\nc;\nd;Old\n') == {'b': ('Old', 0)}
    assert verify(b'a;Hello\nb;Old\nc;\nd;Old\n') == {}
    assert verify(b'a;Hi\nb;Manual\nc;\nd;Old\n') == {}


@pytest.mark.parametrize('variant', ['current', 'before-source-review', 'manual'])
def test_restored_projection_never_imports_a_generated_source_or_loses_a_real_target(variant):
    with fixture.application_fixture() as app:
        runtime = app.extensions['scriptneko']
        actor = Actor(user_id=1)
        project = fixture.project_id()
        source = runtime.paths.projects / 'Fixture' / 'directions.json'
        output = source.parent / 'output' / source.name

        def write_source(direction):
            rows = dict(a='Hello', b=direction, explicit='Go left', blank='Clear me')
            source.write_text(json.dumps({'entries': [{'id': key, 'text': text} for key, text in rows.items()]}),
                              encoding='utf-8')

        def preview():
            return runtime.document_imports.preview(actor, project, {'source_key': source.name})['plan']

        def accept(plan):
            runtime.transfers.apply(actor, project, plan['id'], {c['key']: 'import' for c in plan['changes']})

        def entries():
            return {e['unit_id']: e for e in runtime.editing.entries(project)}

        def save(key, text):
            row = entries()[key]
            runtime.edits.update_entry(actor, project, row['document_id'], row['id'], {
                'changes': {'target_text': text}, 'expected_revision': row['revision'], 'operation_id': uuid4().hex,
            })

        write_source('Go left')
        accept(preview())
        save('a', 'Hi')
        save('explicit', 'Go left')
        save('blank', '')
        if variant != 'current':
            write_source('Go right')
            accept(preview())
            save('a', 'Hello again')
        if variant == 'manual':
            changed = json.loads(output.read_bytes())
            changed['entries'][1]['text'] = 'Manual edit'
            output.write_text(json.dumps(changed), encoding='utf-8')
        original_b = entries()['b']['id']
        before = (source.read_bytes(), output.read_bytes())
        with patch.object(runtime.templates.registry, 'parse', side_effect=AssertionError('runtime parser called')):
            project = _transfer(runtime, project)
        assert before == (source.read_bytes(), output.read_bytes())
        with runtime.edit_work() as work:
            folder = work.connection.execute('SELECT folder FROM projects WHERE id=?', (project,)).fetchone()[0]
            artifacts = work.connection.execute(
                'SELECT revisions FROM export_artifacts a JOIN documents d ON d.id=a.document_id '
                'WHERE d.project_id=?', (project,)
            ).fetchall()
        source = runtime.paths.projects / folder / source.name
        output = source.parent / 'output' / source.name
        assert before == (source.read_bytes(), output.read_bytes())
        assert entries()['b']['id'] != original_b
        if variant == 'manual':
            assert artifacts == []
            assert [(c['key'], c['incoming']['target']) for c in preview()['changes']] == [('b', 'Manual edit')]
            return
        artifact, = artifacts
        assert json.loads(artifact[0]) == {
            'b': dict(id=entries()['b']['id'], revision=0, local=True, fallback=sha256(b'Go left').hexdigest())
        }
        if variant == 'current':
            write_source('Go right')
            plan = preview()
            assert [(c['key'], c['incoming']['target']) for c in plan['changes']] == [('b', None)]
            accept(plan)
        assert preview()['changes'] == []
        stream, _ = runtime.project_exports.build(actor, project, 'edited')
        with stream, ZipFile(stream) as archive:
            assert json.loads(archive.read(source.name))['entries'][1]['text'] == 'Go right'
        save('a', 'Greetings')
        assert preview()['changes'] == []
        assert {k: e['target_text'] for k, e in entries().items()} == {
            'a': 'Greetings', 'b': None, 'explicit': 'Go left', 'blank': '',
        }
        with runtime.edit_work() as work:
            assert work.connection.execute(
                'SELECT 1 FROM translator_translation_memory WHERE project_id=? AND source_text=?',
                (project, 'Go right')
            ).fetchone() is None
