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


@pytest.mark.parametrize('translation', ['Hello', ''])
def test_source_history_reconstruction_needs_a_continuous_chain_and_both_hashes(translation):
    recipe = dict(template_type='csv', config=dict(id_column=0, text_column=1, gender_column=None))
    sources = ['Old', 'Next', 'Newest']
    raw = b'a;Hello\nb;Newest\n'
    entries = {
        'a': dict(id=1, source_text='Hello', target_text=translation, revision=2),
        'b': dict(id=2, source_text='Newest', target_text=None, revision=2),
    }
    units = [dict(key=key, source=e['source_text'], target=e['target_text']) for key, e in entries.items()]
    snapshot = dict(units=units, revisions={'1': 1, '2': 1})
    baseline = dict(snapshot=snapshot, output_hash=sha256(b'a;Hi\nb;Old\n').hexdigest())
    history = {(2, index): dict(old_source_text=old, new_source_text=new, old_text=None, new_text=None)
               for index, (old, new) in enumerate(zip(sources, sources[1:]))}
    history[1, 1] = dict(old_source_text='Hello', new_source_text='Hello', old_text='Hi', new_text=translation)
    registry = default_registry()

    def verify(output, changes=history):
        return _verified_rows(registry, raw, recipe, baseline, sha256(output).hexdigest(),
                              entries, changes, lambda: output)

    output = f'a;{translation}\nb;Old\n'.encode()
    assert verify(output) == {'b': ('Old', 0)}
    assert verify(output.replace(b'Old', b'Next')) == {}  # valid former source but not the reviewed file
    assert verify(output.replace(b'Old', b'')) == {}
    assert verify(output + b'\n') == {}
    assert verify(output, {k: v for k, v in history.items() if k != (2, 0)}) == {}
    assert verify(output, history | {(2, 0): history[2, 0] | {'new_source_text': 'Different'}}) == {}
    for interrupted in ('', 'Old', 'Real translation'):
        assert verify(output, history | {
            (2, 0): history[2, 0] | {'new_text': interrupted},
            (2, 1): history[2, 1] | {'old_text': interrupted},
        }) == {}


def test_different_history_depths_share_one_bounded_document_verification():
    recipe = dict(template_type='csv', config=dict(id_column=0, text_column=1, gender_column=None))
    entries = {'a': dict(id=1, source_text='Hello', target_text='Hi', revision=1)}
    revisions = {'1': 1}
    history, expected = {}, {}
    source, output = ['a;Hello\n'], ['a;Hi\n']
    for depth in range(1, 33):
        key, eid = f'k{depth}', depth + 1
        entries[key] = dict(id=eid, source_text=f'v{depth}', target_text=None, revision=depth)
        revisions[str(eid)] = depth - 1
        for r in range(depth):
            history[eid, r] = dict(old_source_text=f'v{r}', new_source_text=f'v{r + 1}', old_text=None, new_text=None)
        source.append(f'{key};v{depth}\n')
        output.append(f'{key};v0\n')
        expected[key] = ('v0', 0)
    units = [dict(key=key, source=e['source_text'], target=None) for key, e in entries.items()]
    raw = ''.join(source).encode()
    rendered = ''.join(output).encode()
    digest = sha256(rendered).hexdigest()
    baseline = dict(snapshot=dict(units=units, revisions=revisions), output_hash=digest)
    registry = default_registry()
    with patch.object(registry, 'render', wraps=registry.render) as render:
        assert _verified_rows(registry, raw, recipe, baseline, digest, entries, history, lambda: rendered) == expected
        assert render.call_count <= 3


@pytest.mark.parametrize('variant', [
    'current', 'before-source-review', 'manual', 'manual-former', 'many-reviews', 'explicit-same',
])
def test_restored_projection_never_imports_a_generated_source_or_loses_a_real_target(variant):
    with fixture.application_fixture() as app:
        runtime = app.extensions['scriptneko']
        actor = Actor(user_id=1)
        project = fixture.project_id()
        source = runtime.paths.projects / 'Fixture' / 'directions.json'
        output = source.parent / 'output' / source.name

        def write_source(direction):
            rows = dict(a='Hello', b=direction, explicit='Go left')
            if variant != 'explicit-same':
                rows['blank'] = 'Clear me'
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
        save('a', 'Hello' if variant == 'explicit-same' else 'Hi')
        save('explicit', 'Go left')
        if variant != 'explicit-same':
            save('blank', '')
        if variant in ('many-reviews', 'manual-former'):
            for step in ('Go back', 'Go ahead', 'Go up'):
                write_source(step)
                plan = preview()
                assert [(c['key'], c['incoming']['target']) for c in plan['changes']] == [('b', None)]
                accept(plan)
        if variant != 'current':
            write_source('Go right')
            accept(preview())
            if variant != 'explicit-same':
                save('a', 'Hello again')
        assert preview()['changes'] == []
        if variant in ('manual', 'manual-former'):
            manual = 'Go ahead' if variant == 'manual-former' else 'Manual edit'
            changed = json.loads(output.read_bytes())
            changed['entries'][1]['text'] = manual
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
        if variant in ('manual', 'manual-former'):
            assert artifacts == []
            changes = preview()['changes']
            assert [(c['key'], c['incoming']['target']) for c in changes] == [('b', manual)]
            assert changes[0].get('possible_previous_source', False) == (variant == 'manual-former')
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
        if variant == 'explicit-same':
            assert entries()['a']['target_text'] == 'Hello'
        for kind in ('edited', 'output'):
            stream, _ = runtime.project_exports.build(actor, project, kind)
            with stream, ZipFile(stream) as archive:
                assert json.loads(archive.read(source.name))['entries'][1]['text'] == 'Go right'
        save('a', 'Greetings')
        assert preview()['changes'] == []
        expected = {'a': 'Greetings', 'b': None, 'explicit': 'Go left'}
        if variant != 'explicit-same':
            expected['blank'] = ''
        assert {k: e['target_text'] for k, e in entries().items()} == expected
        assert entries()['b']['entry_status'] == 'untranslated'
        assert entries()['b']['source_text'] == 'Go right'
        with runtime.edit_work() as work:
            assert work.connection.execute(
                'SELECT 1 FROM translator_translation_memory WHERE project_id=? AND source_text=?',
                (project, 'Go right')
            ).fetchone() is None


@pytest.mark.parametrize('original', ['', 'Start'], ids=['empty-source', 'explicit-blank-control'])
def test_empty_target_warns_only_when_it_matches_a_former_source(original):
    with fixture.application_fixture() as app:
        runtime = app.extensions['scriptneko']
        actor = Actor(user_id=1)
        project = fixture.project_id()
        source = runtime.paths.projects / 'Fixture' / 'directions.json'
        output = source.parent / 'output' / source.name

        def preview():
            return runtime.document_imports.preview(actor, project, {'source_key': source.name})['plan']

        def apply(plan, b='import'):
            choices = {c['key']: b if c['key'] == 'b' else 'import' for c in plan['changes']}
            runtime.transfers.apply(actor, project, plan['id'], choices)

        def entry(key):
            return next(e for e in runtime.editing.entries(project) if e['unit_id'] == key)

        def write_source(text):
            units = [{'id': 'a', 'text': 'Hello'}, {'id': 'b', 'text': text}]
            source.write_text(json.dumps({'entries': units}), encoding='utf-8')
            apply(preview())

        write_source(original)
        a = entry('a')
        runtime.edits.update_entry(actor, project, a['document_id'], a['id'], {
            'changes': {'target_text': 'Cześć'}, 'expected_revision': a['revision'], 'operation_id': uuid4().hex,
        })
        write_source('Look down')
        assert entry('b')['target_text'] is None and not preview()['changes']
        rows = json.loads(output.read_bytes())
        assert rows['entries'][1]['text'] == original
        rows['entries'][0]['text'] = 'Witaj'
        if original:
            rows['entries'][1]['text'] = ''  # A deliberate external blank without an empty former source.
        output.write_text(json.dumps(rows), encoding='utf-8')

        project = _transfer(runtime, project)
        plan = preview()
        changes = {c['key']: c for c in plan['changes']}
        assert set(changes) == {'a', 'b'}
        assert changes['b']['incoming']['target'] == ''
        assert not changes['a'].get('possible_previous_source', False)
        assert changes['b'].get('possible_previous_source', False) == (original == '')
        apply(plan, b='keep')
        assert entry('b')['target_text'] is None and entry('a')['target_text'] == 'Witaj'
        for kind in ('edited', 'output'):
            stream, _ = runtime.project_exports.build(actor, project, kind)
            with stream, ZipFile(stream) as archive:
                assert json.loads(archive.read(source.name))['entries'][1]['text'] == 'Look down'
        apply(preview())
        assert entry('b')['target_text'] == ''
