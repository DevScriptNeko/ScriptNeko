"""Startup must not parse projects before login; authorized reads stay current."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fixture_data import FixtureData
from scriptneko import create_app
from scriptneko.adapters.format_files import GenericFileTemplate
from scriptneko.services.projects import ProjectError


class StartupDashboardProjectionTests(unittest.TestCase):
    def application(self):
        temporary = tempfile.TemporaryDirectory(prefix='scriptneko-startup-projection-')
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        plugins = root / 'empty-plugins'
        plugins.mkdir()
        app = create_app(root / 'data', testing=True, plugin_root=plugins, defer_workers=True)
        runtime = app.extensions['scriptneko']
        self.addCleanup(runtime.close)
        return app, runtime

    def test_login_is_ready_without_scanning_and_first_authorized_snapshot_is_current(self):
        app, runtime = self.application()
        data = FixtureData(runtime.paths.database)
        admin = data.user('admin', 'fixture-only-password', 'admin')
        member = data.user('member', 'fixture-only-member-password', 'translator')
        template = GenericFileTemplate(dict(schema_version=2, name='startup-json',
            description='Synthetic startup regression', file_extension='.json', template_type='json',
            config=dict(mapping=dict(records=['entries', {'each': True}],
                id=dict(mode='field', value={'pointer': '/id'}),
                sources=[{'pointer': '/text'}], targets=['/translation']))),
            registry=runtime.recipe_store.registry)
        runtime.templates.register_template(template.name, template)
        visible = runtime.projects.create(admin, dict(folder='Visible', name='Visible', templates=[template.name]))
        runtime.projects.create(admin, dict(folder='Private', name='Private', templates=[template.name]))
        data.grant(member, 'Visible', admin)
        for folder in ('Visible', 'Private'):
            (runtime.paths.projects / folder / 'dialogue.json').write_text(
                json.dumps({'entries': [{'id': 'one', 'text': 'Synthetic text'}]}), encoding='utf-8')

        # A premature parser call is a failure, not merely a slow sleep fixture.
        with patch.object(GenericFileTemplate, 'read', side_effect=AssertionError('Premature project parse')):
            runtime.start()
            runtime.start()
            self.assertEqual(app.test_client().get('/login').status_code, 200)
            # Login is immediate, but health requires the supervisor's first successful cycle.
            deadline = time.monotonic() + 5
            while runtime.supervisor_success is None and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertEqual(runtime.supervisor_failures, 0)
            self.assertEqual(app.test_client().get('/healthz').status_code, 200)
        self.assertEqual(runtime.dashboard_files.states, {})

        parsed = []
        original = GenericFileTemplate.read
        def read(selected, path):
            parsed.append(Path(path).parent.name)
            return original(selected, path)
        with patch.object(GenericFileTemplate, 'read', autospec=True, side_effect=read):
            snapshot = runtime.dashboard.snapshot(member)
        self.assertEqual(set(snapshot['projects']), {visible['id']})
        self.assertEqual(parsed, ['Visible'])
        self.assertEqual(snapshot['projects'][visible['id']]['files']['dialogue.json']['status'], 'pending')
        (runtime.paths.projects / 'Visible/dialogue.json').write_text('{"entries":[]}', encoding='utf-8')
        changed = runtime.dashboard.snapshot(member)
        self.assertNotIn('dialogue.json', changed['projects'][visible['id']]['files'])

        with patch.object(runtime.dashboard, 'scan', side_effect=ProjectError('unavailable', 'Synthetic failure')) as scan:
            with self.assertRaises(ProjectError) as caught:
                runtime.dashboard.snapshot(None)
            self.assertEqual(caught.exception.code, 'unauthenticated')
            scan.assert_not_called()
            with self.assertRaises(ProjectError) as caught:
                runtime.dashboard.snapshot(member)
            self.assertEqual(caught.exception.code, 'unavailable')
            scan.assert_called_once()

    def test_required_queue_recovery_failure_still_prevents_runtime_start(self):
        _, runtime = self.application()
        with patch('scriptneko.bootstrap.queue_migration.migrate_queue',
                   side_effect=RuntimeError('Synthetic migration failure')), \
                patch.object(runtime, 'start_background') as background:
            with self.assertRaisesRegex(RuntimeError, 'Synthetic migration failure'):
                runtime.start()
            background.assert_not_called()
            self.assertEqual(runtime.loggers, [])
            self.assertFalse(runtime._workers_ready.is_set())


if __name__ == '__main__':
    unittest.main()
