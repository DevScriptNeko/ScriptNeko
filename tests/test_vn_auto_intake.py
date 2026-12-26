"""Disposable loopback VN scans, real engine activation and native intake."""
from io import BytesIO
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as host
from scriptneko.game_assets.contracts import configuration, profile_from_dict
from scriptneko.game_assets.workspace import _binding
from scriptneko.game_library.models import DiscoveryResult, Installation
from scriptneko.sdk import decode_png_rgba, encode_rgba_png
from scriptneko.services.edits import Actor, Edit
from test_rewrite_renpy_container import fixture as rpa
from test_rewrite_rpyc import fixture as rpc2, say, text


BASE = '/api/v1/local-game-library/'


class VnIntakeTests(host.AppTestCase):
    def setUp(self):
        self.runtime = host.application._get_current_object()
        self.client = self.runtime.app.test_client()
        host.authenticate(self.client)
        self.library = self.runtime.game_library
        self.root = self.runtime.paths.root / 'installations' / 'unknown-vn'
        (self.root / 'renpy').mkdir(parents=True)
        (self.root / 'game').mkdir()
        (self.root / 'renpy/__init__.py').write_bytes(
            b'raise Exception("never run game code")\nversion_tuple = (7, 3, 5, vc_version)\n')
        (self.root / 'renpy/vc_version.py').write_bytes(b'vc_version = 606\n')
        self.source = self.root / 'game/main.rpa'
        data = rpc2([say(text('Private dialogue'), who='actor')], variant='rpc2')
        self.png = encode_rgba_png(1, 1, bytes([230, 41, 5, 255]))
        self.raw = rpa([('intro.rpyc', data), ('art[0].png', self.png), ('hidden.bin', b'unchanged')], protocol=2)
        self.source.write_bytes(self.raw)
        self.library.discover = lambda: DiscoveryResult((Installation('steam', '123', 'Unknown VN', self.root),))

    def wait(self, call):
        end = monotonic() + 30
        while monotonic() < end:
            result = call()
            if result['state'] in ('ready', 'failed', 'cancelled'):
                return result
            sleep(.02)
        self.fail('VN integration timeout')

    def detect(self, folder=False):
        values = {'target_locale': 'pl'}
        if not folder:
            items = self.client.post(BASE + 'scan', json={}).json['items']
            values['installation_id'] = items[0]['installation_id']
        with patch('scriptneko.adapters.local_game_native.WindowsDirectoryPicker') as picker:
            picker.return_value.return_value = self.root
            res = self.client.post(BASE + 'vn-detections', json=values)
            self.assertEqual(res.status_code, 202, res.json)
            key = res.json['detection_id']
            result = self.wait(lambda: self.library.status(1, key))
            self.assertEqual(picker.return_value.called, folder)
        self.assertEqual(result['state'], 'ready', result)
        self.assertFalse(result['matched'])
        self.assertNotIn('Private dialogue', str(result))
        self.assertNotIn(str(self.root), str(result))
        return result

    def test_nested_folder_is_rechecked_before_activation(self):
        self.root = self.root.parent
        detected = self.detect(folder=True)
        self.assertTrue(detected['vn']['nested'])
        token = {'selection_id': detected['candidates'][0]['selection_id']}
        (self.root / 'rival.xp3').write_bytes(b'XP3')
        changed = self.client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(changed.json['code'], 'source_changed')

    def test_ignored_competitor_is_rechecked_before_activation(self):
        rival = self.root / 'rival.xp3'
        rival.write_bytes(b'placeholder')
        detected = self.detect(folder=True)
        token = {'selection_id': detected['candidates'][0]['selection_id']}
        rival.write_bytes(b'XP3')
        changed = self.client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(changed.json['code'], 'source_changed')

    def test_nested_folder_import_and_native_rebuild(self):
        self.root = self.root.parent
        detected = self.detect(folder=True)
        self.assertTrue(detected['vn']['nested'])
        self.assertNotIn('unknown-vn/', str(detected))
        self._native_import(detected)

    def test_native_import_reaches_editor_without_registering_a_game_profile(self):
        self._native_import(self.detect())

    def test_kag_unicode_retry_folder_and_library(self):
        from test_rewrite_xp3 import fixture
        self.root = self.root.parent / 'ordinary-kag'
        self.root.mkdir()
        source = self.root / 'data.xp3'
        raw = fixture([('story.ks', [(1, '今日は晴れ。[p]\n'.encode('cp932'))]),
                       ('art.png', [(0, self.png)])])
        source.write_bytes(raw)
        detected = self.detect(folder=True)
        self.assertEqual(detected['vn']['kag_unicode'], 'available')
        self.assertEqual(detected['status'], 'no_match')
        with patch('scriptneko.adapters.local_game_native.WindowsDirectoryPicker') as picker:
            picker.return_value.return_value = self.root
            installation = self.client.post(BASE + 'scan', json={}).json['items'][0]['installation_id']
            for selection in ({}, {'installation_id': installation}):
                result = self.client.post(BASE + 'vn-detections', json={
                    **selection, 'kag_unicode': True, 'target_locale': 'pl', 'source_locale': 'ja'})
                self.assertEqual(result.status_code, 202)
                ready = self.wait(lambda: self.library.status(1, result.json['detection_id']))
                self.assertEqual(ready['status'], 'unverified')
                self.assertEqual(ready['vn']['kag_unicode'], 'selected')
                self.assertNotIn('kunado_shared_picker', ready['vn'])
                self.assertEqual((ready['vn']['lines'], ready['vn']['images']), (1, 1))
                candidate, = ready['candidates']
                activated = self.client.post(BASE + 'vn-activate', json={'selection_id': candidate['selection_id']})
                self.assertEqual(activated.status_code, 200, activated.json)
        self.assertEqual(source.read_bytes(), raw)

    def test_kag_options_are_boolean_and_mutually_exclusive(self):
        for key in ('kag_unicode', 'kunado_shared_picker', 'wee3_music_metadata'):
            for bad in (1, 'yes', None, []):
                self.assertEqual(self.client.post(BASE + 'vn-detections', json={key: bad}).status_code, 400)
            for other in ('kag_unicode', 'kunado_shared_picker', 'wee3_music_metadata', 'renpy_base', 'amaterasu_latin'):
                if key != other:
                    response = self.client.post(BASE + 'vn-detections', json={
                        key: True, other: True, 'target_locale': 'pl'})
                    self.assertEqual(response.status_code, 400)

    def test_flagged_plain_xp3_folder_and_steam_reach_editor_and_export(self):
        from test_rewrite_xp3 import fixture
        self.root = self.root.parent / 'plain-kag'
        self.root.mkdir()
        self.source = self.root / 'data.xp3'
        text = 'Private dialogue[p]\n'.encode('utf-8-sig')
        self.raw = fixture([('story.ks', [(1, text)]), ('art.png', [(0, self.png)])],
                           zipped_index=True, flags=0x80000000)
        self.source.write_bytes(self.raw)
        folder = self.detect(folder=True)
        self.assertEqual(folder['status'], 'unverified', folder)
        self.assertEqual((folder['vn']['lines'], folder['vn']['images']), (1, 1))
        self._native_import(self.detect(), xp3=True)

    def test_auto_xp3_jpeg_requires_exact_preview_for_lossy_export(self):
        from PIL import Image
        from test_rewrite_xp3 import fixture

        self.root = self.root.parent / 'ordinary-kag'
        self.root.mkdir()
        self.source = self.root / 'data.xp3'
        text = 'Private dialogue[p]\n'.encode('utf-8-sig')
        buffer = BytesIO()
        with Image.new('RGB', (32, 32), (123, 80, 57)) as original:
            original.save(buffer, 'JPEG')
        self.raw = fixture([('story.ks', [(1, text)]), ('art.jpg', [(0, buffer.getvalue())])])
        self.source.write_bytes(self.raw)
        self._native_import(self.detect(folder=True), jpeg=True)

    def _approved_jpeg(self, project, graphic_id, draft, pixels):
        route = f'/api/v1/projects/{project}/graphics/{graphic_id}/native-preview'
        available = self.client.get(route, query_string={'draft': draft})
        self.assertEqual(available.status_code, 200, available.json)
        frame = available.json['frame']
        job = self.client.post(route, json={'drafts': {frame: draft}})
        self.assertEqual(job.status_code, 200, job.json)
        link = route + '/' + job.json['id']
        details = self.client.get(link)
        self.assertEqual(details.json['confirmation'], job.json['confirmation'])
        approved = decode_png_rgba(self.client.get(link + '/' + frame).data)
        self.assertEqual(approved[:2], (32, 32))
        self.assertNotEqual(approved[2], pixels)
        choice = dict(confirm=True, operation_id=uuid4().hex, confirmation=job.json['confirmation'])
        self.assertEqual(self.client.post(link + '/accept', json=dict(choice, confirmation='0'*64)).status_code, 409)
        result = self.client.post(link + '/accept', json=choice)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json, self.client.post(link + '/accept', json=choice).json)
        selected = result.json['versions'][frame]
        self.assertNotEqual(selected, draft)
        versions = self.runtime.project_graphics.versions(Actor(1), project, graphic_id)['versions']
        return next(v for v in versions if v['id'] == selected), approved

    def _native_import(self, detected, *, xp3=False, jpeg=False):
        self.assertEqual(detected['status'], 'unverified', detected)
        candidate, = detected['candidates']
        self.assertFalse(candidate['confirmed'])
        self.assertEqual((detected['vn']['lines'], detected['vn']['images']), (1, 1))
        token = {'selection_id': candidate['selection_id']}
        operation = uuid4().hex
        plan = dict(**token, operation_id=operation, name='My VN', folder='Vn-local',
                    import_kinds=['dialogue', 'image'], source_locale='en', target_locale='pl')
        self.assertEqual(self.client.post(BASE + 'imports', json=plan).status_code, 400)
        activated = self.client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(activated.status_code, 200, activated.json)
        self.assertEqual(activated.json['items'][0]['profile_id'], candidate['profile_id'])
        self.assertNotIn('Private dialogue', str(activated.json))
        changed_target = self.client.post(BASE + 'imports', json=dict(plan, target_locale='tr'))
        self.assertEqual(changed_target.json['code'], 'source_changed')
        self.assertEqual(self.client.post(BASE + 'content', json=token).json['counts'],
                         {'dialogue': 1, 'image': 1, 'video': 0})
        response = self.client.post(BASE + 'imports', json=plan)
        self.assertIn(response.status_code, (200, 202), response.json)
        owner = self.runtime.game_asset_projects
        receipt = self.wait(lambda: owner.status(1, operation))
        self.assertEqual(receipt['state'], 'ready', receipt)
        self.assertEqual(len(receipt['files']), 1)
        self.assertEqual(receipt['inspection']['image'], 1)
        self.assertTrue(receipt['inspection']['native_export_supported'])
        self.assertNotIn(candidate['profile_id'], [p.profile_id for p in self.runtime.game_assets.list_profiles()])
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertEqual(self.client.post(BASE + 'imports', json=plan).status_code, 200)
        self.check_mixed_export(receipt, profile_from_dict(owner._load(operation)['profile']), xp3=xp3, jpeg=jpeg)

    def check_mixed_export(self, receipt, profile, *, xp3=False, jpeg=False):
        project, actor = receipt['project']['id'], Actor(1)
        exports = self.runtime.game_asset_exports

        def exported():
            key = uuid4().hex
            exports.prepare(1, project, key, include_images=True)
            job = self.wait(lambda: exports.status(1, key))
            self.assertEqual(job['state'], 'ready', job)
            output, = job['outputs']
            return exports.file(1, project, key, output['name'])[0]

        self.assertEqual(exported().read_bytes(), self.raw)
        imports = self.runtime.document_imports
        plan = imports.preview(actor, project, {'source_key': receipt['files'][0]})['plan']
        imports.apply(actor, project, plan['id'], {'choices': {item['key']: 'import' for item in plan['changes']}})
        with self.runtime.edit_work() as work:
            row, = work.connection.execute(
                'SELECT e.* FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id '
                'WHERE d.project_id=?', (project,))
        translated = 'Cześć, świecie!'
        change = Edit(project, row['document_id'], row['id'], row['revision'], {'target_text': translated})
        self.runtime.edits.apply(actor, [change], uuid4().hex)

        graphics = self.runtime.project_graphics
        image, = graphics.page(actor, project)['graphics']
        source_id = image['current_source_version_id']
        pixels = bytes([32, 54, 91, 255])
        if jpeg:
            pixels = bytes([249, 20, 124, 255, 22, 240, 179, 255]) * 512
        size = 32 if jpeg else 1
        request = dict(operation_id=uuid4().hex, expected_revision=image['revision'], kind='localized',
                       locale='pl', source_version_id=source_id)
        response = graphics.upload_version(actor, project, image['id'], request,
                                           BytesIO(encode_rgba_png(size, size, pixels)), 'art.png')
        if jpeg:
            draft = response['version']['id']
            version, approved = self._approved_jpeg(project, image['id'], draft, pixels)
            response = {'version': version}
        for state in ('in_review', 'approved'):
            version = response['version']
            review = dict(operation_id=uuid4().hex, expected_revision=version['review_revision'],
                          expected_source_version_id=source_id, state=state, reason='')
            response = graphics.review(actor, project, image['id'], version['id'], review)

        source, = profile.sources
        codec, config = source.archive.codec_id, configuration(source.archive.config)
        assets = self.runtime.game_assets
        members = {}
        with exported().open('rb') as stream:
            index = assets.inspect(codec, stream, config)
            assets.read_members(codec, stream, index, [m.key for m in index.members],
                                lambda member, data: members.update({member.name: data}), config)
        if jpeg:
            self.assertEqual(codec, 'vn_kirikiri:xp3')
            self.assertEqual(set(members), {'story.ks', 'art.jpg'})
            self.assertEqual(members['story.ks'], (translated + '[p]\n').encode('utf-8-sig'))
            item = next(m for m in index.members if m.name == 'art.jpg')
            ref = _binding(item, source.rules).codec
            native = assets.decode(ref.codec_id, members['art.jpg'], configuration(ref.config))
            self.assertEqual(decode_png_rgba(native.frames[0].png), approved)
            self.assertEqual(self.source.read_bytes(), self.raw)
            return
        if xp3:
            self.assertEqual(codec, 'vn_kirikiri:xp3')
            self.assertEqual(dict(config), {'variant': 'standard-flagged-plain-v1'})
            self.assertEqual(set(members), {'story.ks', 'art.png'})
            self.assertEqual([m.state.flags for m in index.members], [0x80000000, 0x80000000])
            self.assertEqual(members['story.ks'], (translated + '[p]\n').encode('utf-8-sig'))
            self.assertEqual(decode_png_rgba(members['art.png']), (1, 1, pixels))
            self.assertEqual(self.source.read_bytes(), self.raw)
            return
        self.assertEqual(members['hidden.bin'], b'unchanged')
        for member in index.members:
            if member.name == 'hidden.bin':
                continue
            ref = _binding(member, source.rules).codec
            data = members[member.name]
            if member.name == 'intro.rpyc':
                doc = self.runtime.templates.registry.parse(ref.codec_id, data, configuration(ref.config))
                self.assertEqual([(unit.source, unit.speaker) for unit in doc.units], [(translated, 'actor')])
            else:
                artwork = assets.decode(ref.codec_id, data, configuration(ref.config))
                self.assertEqual(decode_png_rgba(artwork.frames[0].png), (1, 1, pixels))
        self.assertEqual(set(members), {'intro.rpyc', 'art[0].png', 'hidden.bin'})
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_large_localized_subtree_stays_out_of_the_native_project(self):
        data = rpc2([say(text('Private dialogue'), who='actor')], variant='rpc2')
        files = [('intro.rpyc', data)]
        for i in range(260):
            files.append((f'art/scene{i}.png', self.png))
            files.append((f'tl/de/art/scene{i}.png', b'not a source image'))
        self.raw = rpa(files, protocol=2)
        self.source.write_bytes(self.raw)
        detected = self.detect(folder=True)
        self.assertEqual((detected['vn']['lines'], detected['vn']['images']), (1, 260))
        candidate, = detected['candidates']
        token = {'selection_id': candidate['selection_id']}
        activated = self.client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(activated.status_code, 200, activated.json)
        # /content counts physical input files. The one RPA has both roles.
        self.assertEqual(self.client.post(BASE + 'content', json=token).json['counts'],
                         {'dialogue': 1, 'image': 1, 'video': 0})
        operation = uuid4().hex
        plan = dict(**token, operation_id=operation, name='Base only', folder='Base-only',
                    import_kinds=['dialogue', 'image'], source_locale='en', target_locale='pl')
        response = self.client.post(BASE + 'imports', json=plan)
        self.assertIn(response.status_code, (200, 202), response.json)
        receipt = self.wait(lambda: self.runtime.game_asset_projects.status(1, operation))
        self.assertEqual(receipt['state'], 'ready', receipt)
        self.assertEqual(receipt['inspection']['image'], 260)
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_explicitly_disabled_engine_is_respected(self):
        manager = self.runtime.plugins
        config = manager.config()
        plugins = {**config.get('PLUGINS', {}), 'vn_renpy_container': {'enabled': False}}
        with patch.object(manager, 'config', return_value={**config, 'PLUGINS': plugins}):
            result = self.detect()
        self.assertFalse(result['candidates'])
        self.assertIn('codec_unavailable', result['vn']['issues'])

    def test_folder_rechecks_source_and_rejects_browser_provided_plans(self):
        result = self.detect(folder=True)
        self.assertEqual(result['status'], 'unverified', result)
        item, = result['candidates']
        self.source.write_bytes(b'changed')
        changed = self.client.post(BASE + 'vn-activate', json={'selection_id': item['selection_id']})
        self.assertEqual(changed.json['code'], 'source_changed')
        self.assertEqual(self.client.post(BASE + 'vn-detections', json={'path': str(self.root)}).status_code, 400)
        self.assertEqual(self.client.post(BASE + 'vn-detections', json={'installation_id': None}).status_code, 400)
        fake = dict(name='My VN', folder='Vn-local', operation_id=uuid4().hex, source_locale='en',
                    target_locale='pl', profile_id=item['profile_id'], profile_version=item['version'],
                    files=[{'name': 'game/main.rpa', 'size': len(self.raw)}])
        self.assertEqual(self.client.post('/api/v1/game-assets/imports', json=fake).status_code, 400)

    def test_duplicate_scripts_and_graphics_alone_cannot_create_a_project(self):
        (self.source.parent / 'extra.rpa').write_bytes(self.raw)
        result = self.detect()
        self.assertIn('ambiguous', result['vn']['issues'])
        self.assertEqual(result['candidates'], [])
        self.assertEqual(result['status'], 'no_match')
        image_only = rpa([('other.png', self.png)], protocol=2)
        self.source.write_bytes(image_only)
        (self.source.parent / 'extra.rpa').write_bytes(image_only)
        self.assertIn('no_dialogue', self.detect()['vn']['issues'])
        self.assertEqual(self.source.read_bytes(), image_only)

    def test_expired_folder_request_closes_native_picker(self):
        with patch('scriptneko.adapters.local_game_native.WindowsDirectoryPicker') as picker:
            picker.return_value.return_value = None
            result = self.client.post(BASE + 'vn-detections', json={}).json
            token = result['detection_id']
            self.assertEqual(self.wait(lambda: self.library.status(1, token))['state'], 'cancelled')
            with self.library.lock:
                self.library.detections[token]['expires'] = 0
                self.library._prune()
            picker.return_value.cancel.assert_called_once()

    def test_new_engine_metadata_requires_another_scan(self):
        result = self.detect()
        token = {'selection_id': result['candidates'][0]['selection_id']}
        (self.root / 'renpy/vc_version.py').write_bytes(b'vc_version = 9999\n')
        changed = self.client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(changed.json['code'], 'source_changed')

    def test_new_competing_runtime_requires_another_scan(self):
        result = self.detect()
        token = {'selection_id': result['candidates'][0]['selection_id']}
        (self.root / 'lib/python3.9').mkdir(parents=True)
        (self.root / 'lib/python3.9/os.pyc').write_bytes(b'')
        changed = self.client.post(BASE + 'vn-activate', json=token)
        self.assertEqual(changed.json['code'], 'source_changed')

    def test_new_override_after_activation_requires_another_scan(self):
        result = self.detect(folder=True)
        token = {'selection_id': result['candidates'][0]['selection_id']}
        self.assertEqual(self.client.post(BASE + 'vn-activate', json=token).status_code, 200)
        (self.root / 'game/intro.rpy').write_bytes(b'label start:\n    "Override"\n')
        plan = dict(**token, operation_id=uuid4().hex, name='Changed', folder='Vn-changed',
                    import_kinds=['dialogue', 'image'], source_locale='en', target_locale='pl')
        changed = self.client.post(BASE + 'imports', json=plan)
        self.assertEqual(changed.json['code'], 'source_changed')

    def test_vn_scan_stays_local_and_requires_an_admin(self):
        with patch.object(self.runtime, 'direct_loopback', return_value=False):
            self.assertEqual(self.client.post(BASE + 'vn-detections', json={}).status_code, 403)
        host.authenticate(self.client, admin=False)
        self.assertEqual(self.client.post(BASE + 'vn-detections', json={}).status_code, 403)

    def test_amaterasu_font_map_needs_a_boolean_and_supported_target(self):
        for flag, target in [(1, 'pl'), ('true', 'pl'), (None, 'tr'), (True, 'en'), (True, 'ja')]:
            with self.subTest(flag=flag, target=target):
                result = self.client.post(BASE + 'vn-detections', json={
                    'amaterasu_latin': flag, 'target_locale': target})
                self.assertEqual(result.status_code, 400)
        with patch('scriptneko.adapters.local_game_native.WindowsDirectoryPicker') as picker:
            picker.return_value.return_value = self.root
            for flag, target in [(False, 'en'), (True, 'pl-PL'), (True, 'tr-TR')]:
                with self.subTest(flag=flag, target=target):
                    result = self.client.post(BASE + 'vn-detections', json={
                        'amaterasu_latin': flag, 'target_locale': target})
                    self.assertEqual(result.status_code, 202)
                    key = result.json['detection_id']
                    detected = self.wait(lambda: self.library.status(1, key))
                    self.assertEqual(detected['state'], 'ready')
                    self.assertEqual(detected['vn']['lines'], 1)
                    self.assertFalse(detected['vn']['issues'])
