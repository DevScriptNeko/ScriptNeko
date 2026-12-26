"""Loopback scan, native import, translator edit, export and additive ZIP."""
from hashlib import sha256
from io import BytesIO
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import test_plugin_app as host
from scriptneko.game_library.models import DiscoveryResult, Installation
from scriptneko.services.edits import Actor, Edit

BASE = '/api/v1/local-game-library/'


class LanguageExportTests(host.AppTestCase):
    def wait(self, poll):
        deadline = monotonic() + 30
        while monotonic() < deadline:
            receipt = poll()
            if receipt['state'] in {'ready', 'failed', 'cancelled'}:
                self.assertEqual(receipt['state'], 'ready', receipt)
                return receipt
            sleep(.02)
        self.fail('Timed out waiting for native operation')

    def test_local_export_and_access_control(self):
        runtime = host.application._get_current_object()
        client = runtime.app.test_client()
        host.authenticate(client)
        root = runtime.paths.root / 'installations' / 'renpy'
        (root / 'game').mkdir(parents=True)
        (root / 'renpy').mkdir()
        (root / 'renpy/__init__.py').write_bytes(b'raise Exception("inert")\nversion_tuple = (7, 4, 1, vc_version)\n')
        (root / 'renpy/vc_version.py').write_bytes(b'vc_version = 1270\n')
        (root / 'game/screens.rpy').write_bytes(b'screen preferences():\n    tag menu\n    pass\n')
        script = root / 'game/script.rpy'
        original = b'label start:\n    "Good morning"\n'
        script.write_bytes(original)
        library = runtime.game_library
        library.discover = lambda: DiscoveryResult((Installation('steam', '123', 'Demo', root),))
        item, = client.post(BASE + 'scan', json={}).json['items']
        detect = client.post(BASE + 'vn-detections', json={
            'installation_id': item['installation_id'], 'target_locale': 'pl'})
        detection = self.wait(lambda: library.status(1, detect.json['detection_id']))
        candidate, = detection['candidates']
        token = {'selection_id': candidate['selection_id']}
        activated = client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(activated.status_code, 200, activated.json)
        operation = uuid4().hex
        response = client.post(BASE + 'imports', json=dict(
            **token, operation_id=operation, name='Demo', folder='Vn-local', import_kinds=['dialogue'],
            source_locale='en', target_locale='pl'))
        self.assertIn(response.status_code, (200, 202), response.json)
        receipt = self.wait(lambda: runtime.game_asset_projects.status(1, operation))
        project, actor = receipt['project']['id'], Actor(1)
        exports = runtime.game_asset_exports

        def exported():
            key = uuid4().hex
            exports.prepare(1, project, key, include_images=True)
            self.wait(lambda: exports.status(1, key))
            return BASE + f'projects/{project}/exports/{key}/renpy-language'

        untouched = exported()
        self.assertEqual(client.post(untouched).json['code'], 'renpy_empty')
        imports = runtime.document_imports
        plan = imports.preview(actor, project, {'source_key': receipt['files'][0]})['plan']
        imports.apply(actor, project, plan['id'], {'choices': {item['key']: 'import' for item in plan['changes']}})
        with runtime.edit_work() as work:
            row, = work.connection.execute(
                'SELECT e.* FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id '
                'WHERE d.project_id=?', (project,))
        change = Edit(project, row['document_id'], row['id'], row['revision'], {'target_text': 'Dzień dobry'})
        runtime.edits.apply(actor, [change], uuid4().hex)
        url = exported()
        self.assertEqual(client.post(url, json={'root': str(root)}).status_code, 400)
        self.assertEqual(client.post(url + '?target=fr').status_code, 400)
        self.assertEqual(client.post(url, environ_overrides={'REMOTE_ADDR': '192.0.2.1'}).status_code, 403)
        visitor = runtime.app.test_client()
        host.authenticate(visitor, admin=False)
        self.assertEqual(visitor.post(url).status_code, 403)
        response = client.post(url)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.mimetype, 'application/zip')
        self.assertEqual(response.headers['X-ScriptNeko-Language'], 'scriptneko_pl')
        self.assertEqual(response.headers['X-ScriptNeko-Strings'], '1')
        self.assertIn('no-store', response.headers['Cache-Control'])
        with ZipFile(BytesIO(response.data)) as archive:
            self.assertEqual(len(archive.namelist()), 2)
            self.assertIn('new "Dzień dobry"', archive.read('game/tl/scriptneko_pl/scriptneko_strings.rpy').decode())
            self.assertIn('textbutton "Polski"', archive.read('game/scriptneko_language.rpy').decode())
        self.assertEqual(script.read_bytes(), original)
        self.assertFalse((root / 'game/tl').exists())
        self.assertEqual(client.post(untouched).json['code'], 'renpy_empty')
        script.write_bytes(original + b'# updated by game owner\n')
        self.assertEqual(client.post(url).json['code'], 'source_changed')

    def test_explicit_base_folder_v7(self):
        self._explicit_base_folder(modern=False)

    def test_explicit_base_folder_v8(self):
        self._explicit_base_folder(modern=True)

    def _explicit_base_folder(self, *, modern):
        """Only the folder picker is mocked. Use a separate, empty English TL track."""
        runtime = host.application._get_current_object()
        client = runtime.app.test_client()
        host.authenticate(client)
        root = runtime.paths.root / 'installations' / 'renpy'
        files = {
            'game/script.rpy': (b'label placeholder:\n    "Coffee [name]!"\n    "Coffee [name]!"\n'
                                b'    menu:\n        "Right":\n            "Bye"\n'),
            'game/screens.rpy': b'screen preferences():\n    tag menu\n    pass\n',
            'game/tl/english/story.rpy': b'translate english topic:\n    # actor "Original"\n    actor ""\n',
            'renpy/__init__.py': b'version_tuple = (7, 4, 1, vc_version)\n',
            'renpy/vc_version.py': b'vc_version = 1270\n',
        }
        if modern:
            files['renpy/__init__.py'] = (b'if PY2:\n    version_tuple = (7, 5, 3, vc_version)\n'
                                         b'else:\n    version_tuple = (8, 0, 3, vc_version)\n')
            files['renpy/vc_version.py'] = b'vc_version = 22090809\nofficial = True\nnightly = False\n'
            files.update({f'lib/python3.9/{mod}.pyc': b'' for mod in ('os', 'site', 'types')})
        for path, data in files.items():
            (root / path).parent.mkdir(exist_ok=True, parents=True)
            (root / path).write_bytes(data)
        languages = {'source_locale': 'en', 'target_locale': 'pl'}
        # A synthetic picker needs a local discovery provider on non-Windows hosts.
        with patch.object(runtime.game_library, 'discover', return_value=DiscoveryResult(())), \
                patch('scriptneko.adapters.local_game_native.WindowsDirectoryPicker') as picker:
            picker.return_value.return_value = root
            detect = client.post(BASE + 'vn-detections', json=dict(languages, renpy_base=True))
            self.assertEqual(detect.status_code, 202, detect.json)
            receipt = self.wait(lambda: runtime.game_library.status(1, detect.json['detection_id']))
            self.assertTrue(picker.return_value.called)
        self.assertEqual(receipt['vn']['lines'], 4, receipt)
        candidate, = receipt['candidates']
        token = {'selection_id': candidate['selection_id']}
        activated = client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(activated.status_code, 200, activated.json)
        operation = uuid4().hex
        imported = client.post(BASE + 'imports', json=dict(
            **token, **languages, operation_id=operation, name='Demo', folder='Vn-local', import_kinds=['dialogue']))
        self.assertIn(imported.status_code, (200, 202), imported.json)
        receipt = self.wait(lambda: runtime.game_asset_projects.status(1, operation))
        project, actor = receipt['project']['id'], Actor(1)
        imports = runtime.document_imports
        source, = receipt['files']
        plan = imports.preview(actor, project, {'source_key': source})['plan']
        imports.apply(actor, project, plan['id'], {'choices': {item['key']: 'import' for item in plan['changes']}})
        with runtime.edit_work() as work:
            rows = work.connection.execute(
                'SELECT e.* FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id '
                'WHERE d.project_id=? ORDER BY e.unit_order', (project,)).fetchall()
        self.assertEqual([row['source_text'] for row in rows], ['Coffee [name]!', 'Coffee [name]!', 'Right', 'Bye'])
        changes = [Edit(project, row['document_id'], row['id'], row['revision'], {'target_text': text})
                   for row, text in zip(rows, ['Kawa [name]!', 'Kawa [name]!', 'W prawo', 'Żegnaj'])]

        def export(edits):
            runtime.edits.apply(actor, edits, uuid4().hex)
            key = uuid4().hex
            runtime.game_asset_exports.prepare(1, project, key, include_images=True)
            self.wait(lambda: runtime.game_asset_exports.status(1, key))
            return client.post(BASE + f'projects/{project}/exports/{key}/renpy-language')

        self.assertEqual(export(changes[:1]).json['code'], 'renpy_repeated')
        result = export(changes[1:])
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.headers['X-ScriptNeko-Strings'], '3')
        # Pin the exact artifacts used in the two isolated SDK checks.
        with ZipFile(BytesIO(result.data)) as archive:
            self.assertEqual({name: sha256(archive.read(name)).hexdigest() for name in archive.namelist()}, {
                'game/scriptneko_language.rpy': '7cc701c16848ad94a8a09287d36b84dee9245956cc3ef6512719d2309039d173',
                'game/tl/scriptneko_pl/scriptneko_strings.rpy':
                    '42959979918a2c64f316ad41d7c88155b389737fd970e121be569081cb491001',
            })
        self.assertEqual({p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()},
                         files)
