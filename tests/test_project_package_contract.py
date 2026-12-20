"""Documented schemas validate real lifecycle responses, including both summaries."""
import json
from pathlib import Path
from unittest import TestCase
from uuid import uuid4

from jsonschema import Draft202012Validator

import test_project_package_http as fixture


class ProjectPackageContractTests(TestCase):
    def test_http_lifecycle_matches_published_openapi(self):
        fixture.ProjectPackageHTTPTests.setUpClass()
        host = fixture.ProjectPackageHTTPTests()
        host.setUp()
        self.addCleanup(host.doCleanups)
        document = json.loads((Path(__file__).resolve().parents[1] / 'schemas/project-packages.openapi.json').read_text(encoding='utf-8'))

        def check(name, value):
            validator = Draft202012Validator({'$ref': '#/components/schemas/' + name,
                                             'components': document['components']})
            validator.validate(value)

        identity = host.upload()
        check('OperationResponse', host.admin.get(host.operation_url(identity)).json)
        check('OperationResponse', host.admin.put(host.operation_url(identity, '/parts/0'),
              data=host.archive, content_type='application/octet-stream').json)
        check('OperationResponse', host.admin.post(host.operation_url(identity, '/validate'), json={}).json)
        host.executor.drain()
        check('OperationResponse', host.admin.get(host.operation_url(identity)).json)
        check('OperationResponse', host.admin.post(host.operation_url(identity, '/apply'), json={}).json)
        host.executor.drain()
        imported = host.admin.get(host.operation_url(identity)).json
        check('OperationResponse', imported)
        project = imported['operation']['result']['project_id']
        project_url = '/api/v1/projects/' + project + '/packages'
        check('ExtensionsResponse', host.admin.get(project_url + '/extensions').json)
        check('AIListResponse', host.admin.get(project_url + '/ai-history').json)
        exported = host.admin.post(project_url, json={'operation_id': uuid4().hex})
        check('OperationResponse', exported.json)
        host.executor.drain()
        check('OperationResponse', host.admin.get(host.operation_url(exported.json['operation']['id'])).json)
        check('SuccessResponse', host.admin.delete(host.operation_url(identity)).json)
