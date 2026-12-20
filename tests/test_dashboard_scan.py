"""Real parser/selection behavior and bounded filesystem work on fake projects."""
from hashlib import sha256
import gc
import json
import os
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
import weakref

from scriptneko.adapters.dashboard_files import DashboardFiles
from scriptneko.adapters import dashboard_files
from scriptneko.adapters.format_files import GenericFileTemplate
from scriptneko.adapters.project_recipes import ProjectRecipes
from scriptneko.adapters.queue_baselines import recipe_digest
from scriptneko.adapters import translation_jobs
from scriptneko.formats.builtins import default_registry
from scriptneko.services.projects import ProjectError


def recipe(name='first', *, skip=False):
    return dict(schema_version=2, name=name, description='Synthetic scan regression',
        file_extension='.json', template_type='json', config=dict(skip_existing_targets=skip,
        mapping=dict(records=['entries', {'each': True}], id=dict(mode='field', value={'pointer':'/id'}),
                     sources=[{'pointer':'/text'}], targets=['/translation'])))


class DashboardScanTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.folder = self.root / 'Project'
        self.folder.mkdir()
        self.templates = ProjectRecipes(catalog=None, store=SimpleNamespace(lock=RLock(),
            registry=default_registry(), definitions=lambda: [recipe()]))
        self.project = dict(id='synthetic-project', folder='Project', templates=['first'])
        self.scanner = DashboardFiles(self.root, self.templates)
        self.path = self.write('dialogue.json', 'Invented source')

    def write(self, name, text, translation=''):
        path = self.folder / name
        path.write_text(json.dumps({'entries':[dict(id='one', text=text, translation=translation)]}), encoding='utf8')
        return path

    def scan(self, names=None, baselines=None):
        return self.scanner.scan([self.project], names or {}, baselines or {})

    def test_cold_json_selection_parses_once_and_retains_no_document(self):
        original = GenericFileTemplate.read
        documents = []
        def read(template, path):
            document = original(template, path)
            documents.append(weakref.ref(document))
            return document
        with patch.object(GenericFileTemplate, 'read', autospec=True, side_effect=read) as reads:
            self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'pending')
        self.assertEqual(reads.call_count, 1)
        gc.collect()
        self.assertTrue(all(reference() is None for reference in documents))

    def test_irrelevant_suffixes_never_reach_per_file_path_resolution(self):
        for suffix in ('.png', '.hg3', '.int', '.bin'):
            (self.folder / ('unrelated' + suffix)).write_bytes(b'invented')
        original = dashboard_files.within
        def checked(*parts):
            if str(parts[-1]).startswith('unrelated'):
                self.fail('Unrelated filename reached expensive path resolution')
            return original(*parts)
        with patch.object(dashboard_files, 'within', side_effect=checked):
            self.assertEqual(set(self.scan()), {(self.project['id'], self.path.name)})

    def test_json_structure_validation_and_skip_existing_targets_are_preserved(self):
        self.templates.register_template('first', GenericFileTemplate(recipe(skip=True)))
        self.write('dialogue.json', 'Invented source', 'Translated')
        (self.folder / 'names.json').write_text('{"names":["Alice"]}', encoding='utf8')
        states = self.scan()
        self.assertEqual(set(states), {(self.project['id'], self.path.name)})
        self.assertEqual(states[self.project['id'], self.path.name]['status'], 'empty')
        self.write('dialogue.json', 'Invented source', '  ')
        self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'pending')

    def test_priority_and_explicit_recipe_choices_keep_their_empty_semantics(self):
        self.templates.register_template('first', GenericFileTemplate(recipe(skip=True)))
        self.templates.register_template('second', GenericFileTemplate(recipe('second')))
        self.project['templates'] = ['first', 'second']
        self.write('dialogue.json', 'Invented source', 'Translated')
        self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'empty')
        self.project['templates'] = ['second', 'first']
        self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'pending')
        self.project['templates'] = ['first', 'second']
        self.assertEqual(self.scan({(self.project['id'], self.path.name):'second'})[self.project['id'], self.path.name]['status'], 'pending')

    def test_content_change_between_match_and_empty_falls_back_to_current_parse(self):
        self.templates.register_template('first', GenericFileTemplate(recipe(skip=True)))
        self.write('dialogue.json', 'Invented source', 'Translated')
        original = self.templates.match_file
        def match(*args, **kwargs):
            selected = original(*args, **kwargs)
            self.write('dialogue.json', 'Changed source', '')
            return selected
        with patch.object(self.templates, 'match_file', side_effect=match):
            self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'pending')

    def test_same_mtime_size_and_recipe_content_changes_invalidate_classification(self):
        self.scan()
        stamp = self.path.stat()
        self.write('dialogue.json', 'A larger invented source')
        os.utime(self.path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'pending')
        template = self.templates.get_template('first')
        template.config['mapping']['records'] = ['missing', {'each':True}]
        self.assertEqual(self.scan(), {})

    def test_custom_match_score_only_and_overridden_score_remain_supported(self):
        class Excluded(GenericFileTemplate):
            def match_score(self, filepath):
                return None
        self.templates.register_template('first', Excluded(recipe()))
        self.assertEqual(self.scan(), {})
        custom = SimpleNamespace(name='custom', file_extension='.json', template_type='json',
            recipe={'custom':True}, match_score=lambda path:(1,1,1), extract_texts=lambda path:[('one','N','Source','')])
        # Namespace is unhashable; the existing dashboard contract keys recipes
        # by object identity, so use the same supported ordinary-object shape.
        class Custom:
            pass
        value = Custom()
        value.__dict__.update(custom.__dict__)
        self.templates.register_template('custom', value)
        self.project['templates'] = ['custom']
        self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'pending')

    def test_custom_extraction_override_controls_empty_state(self):
        class NoExtractableUnits(GenericFileTemplate):
            def extract_texts(self, filepath):
                return []
        instance = GenericFileTemplate(recipe())
        instance.extract_texts = lambda filepath: []
        for template in (NoExtractableUnits(recipe()), instance):
            with self.subTest(kind=type(template).__name__):
                self.templates.register_template('first', template)
                self.scanner.invalidate(self.project['id'])
                self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'empty')
        current = GenericFileTemplate(recipe())
        self.templates.register_template('first', current)
        self.scanner.invalidate(self.project['id'])
        self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'pending')
        current.extract_texts = lambda filepath: []
        self.scanner.invalidate(self.project['id'])
        self.assertEqual(self.scan()[self.project['id'], self.path.name]['status'], 'empty')

    def test_warm_historical_baselines_still_hash_same_stat_source_bytes(self):
        selected = self.templates.get_template('first')
        baselines = {(self.project['id'], self.path.name): {'baseline':dict(released=False, issues=[],
            source_hash=sha256(self.path.read_bytes()).hexdigest(), recipe_hash=recipe_digest(selected.recipe),
            completed={}, total=1), 'sources':{}}}
        self.scan(baselines=baselines)
        stamp = self.path.stat()
        self.path.write_bytes(self.path.read_bytes().replace(b'Invented', b'Modified'))
        os.utime(self.path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        with patch.object(translation_jobs, 'source_digest', wraps=translation_jobs.source_digest) as digests:
            self.assertEqual(self.scan(baselines=baselines)[self.project['id'], self.path.name]['status'], 'error')
        self.assertEqual(digests.call_count, 1)

    def test_matching_file_path_is_still_validated(self):
        original = dashboard_files.within
        def checked(*parts):
            if str(parts[-1]) == self.path.name:
                raise ValueError('Synthetic matching-path refusal')
            return original(*parts)
        with patch.object(dashboard_files, 'within', side_effect=checked), self.assertRaises(ProjectError):
            self.scan()


if __name__ == '__main__':
    unittest.main()
