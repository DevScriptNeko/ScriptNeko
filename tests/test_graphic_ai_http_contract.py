"""Actual HTTP adapters and public schemas over offline workflow providers."""
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
import test_graphic_ai_workflow as workflow_fixture
from scriptneko.sdk import ImageInputCapability, ImageEditCapability


class GraphicAiHttpContractTests(fixture.AppTestCase):
    enable = workflow_fixture.GraphicWorkflowTests.enable
    execute_claim = workflow_fixture.GraphicWorkflowTests.execute_claim
    step = workflow_fixture.GraphicWorkflowTests.step

    def setUp(self):
        workflow_fixture.GraphicWorkflowTests.setUp(self)
        self.runtime.ai_team = self.team
        self.runtime.graphic_ai_workflow = self.workflow
        self.runtime.graphic_image_edits = self.edits
        self.runtime.graphic_ai_provider = SimpleNamespace(describe=lambda: dict(
            providers=[dict(id='fixture', name='Offline vision', output_token_limit=True,
                image_input=ImageInputCapability(max_images=10).public(),
                model_editable=True, model_default='vision-fixture')],
            image_editors=[dict(id='fixture', name='Offline image edit',
                model_default='image-fixture', capability=ImageEditCapability().public())]))
        self.browser = self.runtime.app.test_client()
        fixture.authenticate(self.browser)
        self.base = '/api/v1/projects/' + self.project + '/ai-team'
        self.document = json.loads((Path(__file__).resolve().parents[1] /
                                    'schemas/ai-team.openapi.json').read_text())

    def validate(self, name, value):
        errors = Draft202012Validator({'$ref': '#/components/schemas/' + name,
                                      'components': self.document['components']}).iter_errors(value)
        self.assertEqual([(error.json_path, error.message[:400]) for error in errors], [])

    def start_http(self):
        configuration = self.browser.get(self.base + '/graphics/config')
        self.assertEqual(configuration.status_code, 200, configuration.json)
        self.validate('GraphicsWorkflowConfiguration', configuration.json)
        command = dict(operation_id=uuid4().hex, config_revision=configuration.json['revision'],
                       scope=dict(kind='selected', graphic_ids=[self.gid]), confirm_cost=True)
        response = self.browser.post(self.base + '/graphics/runs', json=command)
        self.assertEqual(response.status_code, 200, response.json)
        self.validate('GraphicsWorkflowRunResult', response.json)
        return response.json['run']['id'], command

    def test_configuration_and_lazy_details_have_actual_canonical_shapes(self):
        self.enable()
        rid, command = self.start_http()
        self.step()
        self.step()
        details = self.browser.get(self.base + '/runs/' + rid)
        self.assertEqual(details.status_code, 200, details.json)
        self.validate('Detail', details.json)
        item = details.json['graphics_workflow']['items'][0]
        self.assertIsInstance(item['result']['detect']['scope_coverage'], (float, int))
        self.assertNotIn('request', details.json['attempts'][0])
        asset = self.browser.get(self.base + '/runs/' + rid + '/graphics/' + self.gid)
        self.assertEqual(asset.status_code, 200, asset.json)
        self.validate('GraphicsWorkflowAssetDetail', asset.json)
        self.assertEqual(asset.json['analyses']['detect']['image_reference'],
                         dict(kind='project_version', id=self.vid))
        aid = details.json['attempts'][0]['id']
        attempt = self.browser.get(self.base + '/runs/' + rid + '/attempts/' + aid)
        self.assertEqual(attempt.status_code, 200, attempt.json)
        self.validate('AttemptDetail', attempt.json)
        self.assertEqual(attempt.json['attempt']['request']['graphic_id'], self.gid)
        self.assertTrue(attempt.json['attempt']['response'])
        replay = self.browser.post(self.base + '/graphics/runs', json=command)
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json['run']['id'], rid)
        self.assertEqual(self.analysis.calls, 1)
        self.assertEqual(self.editor.calls, 0)

    def test_mutations_require_admin_and_reads_recheck_project_module(self):
        self.enable()
        rid, command = self.start_http()
        member = self.runtime.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertEqual(member.post(self.base + '/graphics/runs', json=command).status_code, 403)
        self.assertEqual(member.patch(self.base + '/graphics/config', json={}).status_code, 403)
        self.assertEqual(self.browser.get(self.base + '/runs/' + rid + '/attempts/' + 'f'*32).status_code, 404)
        self.assertEqual(self.browser.get(self.base + '/runs/' + rid + '/graphics/' + 'f'*32).status_code, 404)
        fixture.set_project_features('Fixture', allow_graphics=False)
        response = self.browser.get(self.base + '/runs/' + rid + '/graphics/' + self.gid)
        self.assertIn(response.status_code, (403, 404))

    def test_run_filter_and_rejected_unknown_parameters_do_not_create_work(self):
        self.enable()
        rid, _ = self.start_http()
        response = self.browser.get(self.base + '/runs?kind=graphics&limit=1&offset=0')
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['items'][0]['id'], rid)
        self.assertEqual(self.browser.get(self.base + '/runs?kind=dialogues').json['total'], 0)
        for suffix in ('/runs?kind=evil', '/runs?kind=graphics&kind=dialogues',
                       '/runs/' + rid + '/graphics/' + self.gid + '?download=1'):
            self.assertEqual(self.browser.get(self.base + suffix).status_code, 400)
        self.assertEqual(self.analysis.calls, 0)
        self.assertEqual(self.editor.calls, 0)
