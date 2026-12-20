"""The source gate prevents a removed ambiguous project selector returning."""
import unittest

from tools.check_architecture import violations


class IdentityBoundaryTests(unittest.TestCase):
    def test_removed_selector_is_rejected_at_definition_and_at_caller(self):
        for source in ['def get(identity, *, by_folder=False): pass',
                       'repo.get(folder, by_folder=True)',
                       'def get(project_or_folder): pass']:
            with self.subTest(source=source):
                self.assertTrue(violations('src/scriptneko/services/projects.py', source))

    def test_explicit_location_resolution_and_id_service_have_one_meaning(self):
        self.assertEqual(violations('editor_bp.py', 'project = work.projects.at_location(folder)\nservice.get(actor_id, project.id)'), [])
        self.assertEqual(violations('src/scriptneko/services/projects.py', 'def get(project_id): return repo.get(project_id)'), [])
