"""Recipe storage acceptance uses temporary installations and real HTTP/CSRF."""

import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from test_plugin_app import AppTestCase, application, authenticate


def recipe(name, text="text"):
    return {'schema_version': 2,
        "name": name,
        "file_extension": ".json",
        "template_type": "json",
        "config": {"mapping": {"records": [{"each": True}],
            "id": {"mode": "field", "value": {"pointer": "/id"}},
            "sources": [{"pointer": "/" + text}]}},
        "sample_content": '[{"id":"one","text":"Hello","body":"Bye"}]',
    }


class RecipeStoreTests(AppTestCase):
    def setUp(self):
        self.runtime = application._get_current_object()
        self.client = self.runtime.app.test_client()
        authenticate(self.client)

    def command(self, data, revision=None, operation=None):
        from uuid import uuid4
        return dict(recipe=data, revision=revision, operation_id=operation or str(uuid4()))

    def save(self, data):
        current = self.get(data['name'])
        response = self.client.post('/api/v1/recipes', json=self.command(data,
            current.json['revision'] if current.status_code == 200 else None))
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def get(self, name):
        return self.client.get('/api/v1/recipes/item', query_string={'name':name})

    def delete(self, name, revision):
        from uuid import uuid4
        return self.client.delete('/api/v1/recipes/item', json=dict(name=name, revision=revision, operation_id=str(uuid4())))

    def test_colliding_names_and_unicode_are_independent(self):
        names = ['QA <recipe>', 'QA recipe', "QA 'recipe'", '翻訳', 'Case', 'case', 'nested/name']
        for name in names:
            self.save(recipe(name))
        self.save(recipe(names[0], 'body'))
        self.assertEqual(self.get(names[1]).json['template']['config']['mapping']['sources'], [{'pointer': '/text'}])
        self.assertEqual(self.delete(names[0],self.get(names[0]).json['revision']).status_code,200)
        self.assertEqual(self.get(names[0]).status_code,404)
        self.assertEqual(self.get(names[1]).status_code,200)

    def test_runtime_rejects_flat_files_and_never_reads_sidecars(self):
        path=self.runtime.paths.templates/'hand-authored.json'
        data=recipe('My recipe');sample=data.pop('sample_content')
        path.write_text(json.dumps(data),encoding='utf-8')
        samples=self.runtime.paths.templates/'samples';samples.mkdir()
        sidecar=samples/'hand-authored.sample';sidecar.write_text(sample,encoding='utf-8')
        self.assertEqual(self.get('My recipe').status_code,400)
        path.unlink()
        self.save(data | {'sample_content': sample})
        data['description']='Changed';self.save(data)
        sidecar.write_text('stale sidecar',encoding='utf-8')
        current=self.get('My recipe').json
        self.assertEqual(current['template']['sample_content'],sample)
        self.assertEqual(self.delete('My recipe',current['revision']).status_code,200)
        tombstone=next(json.loads(p.read_text())['record'] for p in self.runtime.paths.templates.glob('*.json')
                       if json.loads(p.read_text())['record']['name'] == 'My recipe')
        self.assertTrue(tombstone['deleted']);self.assertIsNone(tombstone['recipe'])
        self.assertEqual(self.get('My recipe').status_code,404)

    def test_duplicate_names_fail_closed_in_storage_and_registry(self):
        for filename in ['a.json','b.json']:
            from scriptneko.adapters.recipe_storage import STORAGE_VERSION, encoded, digest
            data=recipe('Duplicate')
            (self.runtime.paths.templates/filename).write_bytes(encoded(dict(storage_version=STORAGE_VERSION, record=dict(
                name=data['name'], recipe=data, revision=digest(data), deleted=False, receipt=None, creations=[]))))
        self.runtime.templates.load_definitions()
        self.assertIsNone(self.runtime.templates.get_template('Duplicate'))
        self.assertEqual(self.get('Duplicate').status_code,409)
        self.assertEqual(self.client.get('/api/v1/recipes').status_code,409)
        self.assertEqual(self.client.post('/api/v1/recipes',json=self.command(recipe('Duplicate'))).status_code,409)

    def test_failed_write_invalid_sample_and_stale_revision_preserve_snapshot(self):
        self.save(recipe('Atomic'));before=self.get('Atomic').json
        command=self.command(recipe('Atomic','body'),before['revision'])
        with patch('scriptneko.adapters.recipe_store.atomic_write',side_effect=OSError('private disk path')):
            response=self.client.post('/api/v1/recipes',json=command)
        self.assertEqual(response.status_code,503);self.assertNotIn('private',response.text)
        self.assertEqual(self.get('Atomic').json,before)
        command['recipe']['sample_content']='not JSON'
        self.assertEqual(self.client.post('/api/v1/recipes',json=command).status_code,400)
        self.assertEqual(self.get('Atomic').json,before)
        self.assertEqual(self.client.post('/api/v1/recipes',json=self.command(recipe('Atomic'))).status_code,409)

    def test_concurrent_creations_and_updates_have_one_winner(self):
        def execute(command):
            client=self.runtime.app.test_client();authenticate(client)
            return client.post('/api/v1/recipes',json=command).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            commands=[self.command(recipe('Concurrent')) for _ in range(2)]
            self.assertEqual(sorted(pool.map(execute,commands)),[200,409])
        revision=self.get('Concurrent').json['revision']
        with ThreadPoolExecutor(max_workers=2) as pool:
            commands=[self.command(recipe('Concurrent',field),revision) for field in ['text','body']]
            self.assertEqual(sorted(pool.map(execute,commands)),[200,409])
        authenticate(self.client,admin=False)
        self.assertEqual(self.client.post('/api/v1/recipes',json=self.command(recipe('Denied'))).status_code,403)

    def test_preview_uses_adapters_without_writing_and_requires_admin(self):
        before = sorted(path.name for path in self.runtime.paths.templates.iterdir())
        data = {'schema_version': 2,
            "name": "Preview",
            "file_extension": ".custom",
            "template_type": "sc",
            "config": {},
            "sample_content": "\n".join(
                f".message {i} voice-id Alice Hello {i}" for i in range(8)
            ),
        }
        response = self.client.post("/api/v1/recipes/preview", json=data)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["total"], 8)
        self.assertEqual(len(response.json["units"]), 5)
        self.assertEqual(
            response.json["units"][0],
            {"key": "0", "source": "Hello 0", "speaker": "Alice", "gender": "unknown"},
        )
        self.assertEqual(
            sorted(path.name for path in self.runtime.paths.templates.iterdir()), before
        )
        invalid = data | {
            "template_type": "unity",
            "sample_content": '1 string text = "bad"',
        }
        self.assertEqual(
            self.client.post("/api/v1/recipes/preview", json=invalid).status_code, 400
        )
        xml = data | {
            "template_type": "xml",
            "config": {"base_unit_xpath": ".//u:entry", "id_source": "@id",
                       "source_path": "u:source", "namespace_map": {"u": "urn:sample"}},
            "sample_content": '<root xmlns="urn:sample">' + ''.join(
                f'<entry id="{i}"><source>Hello {i}</source></entry>' for i in range(8)
            ) + '</root>',
        }
        response = self.client.post("/api/v1/recipes/preview", json=xml)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["total"], 8)
        self.assertEqual(len(response.json["units"]), 5)
        from xml.dom import minidom
        for unit in response.json["units"]:
            row = minidom.parseString(unit["sample_xml"]).documentElement
            self.assertEqual(row.namespaceURI, "urn:sample")
            self.assertEqual(row.getAttribute("id"), unit["key"])
        self.assertEqual(sorted(path.name for path in self.runtime.paths.templates.iterdir()), before)
        self.assertEqual(response.json["units"][0]["target"], None)
        self.assertEqual(response.json["units"][0]["target_field"], "u:source")
        xml_targets = xml | {
            "config": {**xml["config"], "target_path": "u:translations/u:target", "write_target": True},
            "sample_content": '<root xmlns="urn:sample">' + ''.join(
                f'<entry id="{i}"><source>Hello {i}</source><translations><target>{"" if i == 0 else "Old"}</target></translations></entry>'
                for i in range(6)
            ) + '</root>',
        }
        response = self.client.post("/api/v1/recipes/preview", json=xml_targets)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["units"][0]["target"], "")
        self.assertEqual(response.json["units"][1]["target"], "Old")
        self.assertEqual(response.json["units"][0]["target_field"], "u:translations/u:target")
        # The sixth unit is outside the visible preview, but cannot be written.
        invalid_target = xml_targets | {"sample_content": xml_targets["sample_content"].replace(
            '<entry id="5"><source>Hello 5</source><translations><target>Old</target></translations></entry>',
            '<entry id="5"><source>Hello 5</source></entry>')}
        response = self.client.post("/api/v1/recipes/preview", json=invalid_target)
        self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(response.json["diagnostic"]["code"], "target_path")
        legacy = invalid_target | {"config": {**invalid_target["config"], "write_target": False}}
        self.assertEqual(self.client.post("/api/v1/recipes/preview", json=legacy).status_code, 200)
        creatable = invalid_target | {"config": {**invalid_target["config"], "target_path": "u:target"}}
        self.assertEqual(self.client.post("/api/v1/recipes/preview", json=creatable).status_code, 200)
        self.assertEqual(sorted(path.name for path in self.runtime.paths.templates.iterdir()), before)
        json_recipe = data | {
            "template_type": "json",
            "config": {"mapping": {"records": [{"each": True}], "id": {"mode": "key"},
                "sources": [{"pointer": "/source"}], "required": [{"pointer": "/ready"}],
                "targets": ["/target", "/legacy"]}},
            "sample_content": json.dumps([{"source": "Excluded"}] + [
                {"source": f"Source {i}", "ready": False, **({"target": ""} if i == 0 else {"legacy": "Old"} if i == 1 else {})}
                for i in range(8)
            ]),
        }
        response = self.client.post("/api/v1/recipes/preview", json=json_recipe)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["total"], 8)
        self.assertEqual(len(response.json["units"]), 5)
        self.assertEqual([u["key"] for u in response.json["units"]], [str(i) for i in range(1, 6)])
        self.assertEqual([u["target"] for u in response.json["units"]], ["", "Old", None, None, None])
        self.assertEqual([u["target_field"] for u in response.json["units"]], ["/1/target", "/2/legacy", "/3/target", "/4/target", "/5/target"])
        for unit in response.json["units"]:
            self.assertEqual(unit["sample_json"]["source"], unit["source"])
        self.assertEqual(sorted(path.name for path in self.runtime.paths.templates.iterdir()), before)
        csv_recipe = data | {
            "template_type": "csv", "config": {"has_header": True, "delimiter": ";", "id_mode": "row",
                "id_column": 0, "text_column": 1, "target_column": 2, "gender_column": None},
            "sample_content": 'id;source;target\n;"First;\nline";\n\n;Second;Old\n' +
                '\n'.join(f';Source {i}' for i in range(6)),
        }
        response = self.client.post("/api/v1/recipes/preview", json=csv_recipe)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["total"], 8)
        self.assertEqual(len(response.json["units"]), 5)
        self.assertEqual([u["key"] for u in response.json["units"]], ["row:1", "row:3", "row:4", "row:5", "row:6"])
        self.assertEqual([u["target"] for u in response.json["units"]], ["", "Old", None, None, None])
        self.assertEqual(response.json["units"][0]["sample_csv"], ["", "First;\nline", ""])
        self.assertTrue(all(u["target_field"] == 2 for u in response.json["units"]))
        malformed = csv_recipe | {"sample_content": csv_recipe["sample_content"] + '\nmissing-source'}
        self.assertEqual(self.client.post("/api/v1/recipes/preview", json=malformed).status_code, 400)
        self.assertEqual(sorted(path.name for path in self.runtime.paths.templates.iterdir()), before)
        authenticate(self.client, admin=False)
        self.assertEqual(
            self.client.post("/api/v1/recipes/preview", json=data).status_code, 403
        )
