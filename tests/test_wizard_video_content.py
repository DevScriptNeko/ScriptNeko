# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic game installation. No game executables or external media."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_game_library_intake as library
import test_plugin_app as host
from scriptneko.adapters.game_library_content import inspect_content

BASE = '/api/v1/local-game-library'
VIDEO = b'\x00\x00\x00\x18ftypisom' + bytes(range(256))


class WizardVideoTests(unittest.TestCase):
    plan = library.LocalLibraryTests.plan
    detect = library.LocalLibraryTests.detect
    check_schema = library.LocalLibraryTests.check_schema
    ready = library.LocalLibraryTests.ready

    def setUp(self):
        plugins = self.enterContext(TemporaryDirectory())
        self.enterContext(host.application_fixture(plugin_root=Path(plugins)))
        library.LocalLibraryTests.setUp(self)
        self.installation.store = 'steam'
        self.installation.store_id = '88321'
        self.video = self.game_root / 'Movies' / 'Intro.mp4'
        self.video.parent.mkdir()
        self.video.write_bytes(VIDEO)
        catalog = {'88321': [
            dict(name='Movies/intro.mp4', size=len(VIDEO), fingerprint=sha256(VIDEO).hexdigest()),
            dict(name='fake.mp4', size=len(VIDEO), fingerprint=sha256(VIDEO).hexdigest()),
        ]}
        (self.game_root / 'fake.mp4').write_bytes(VIDEO[:-1] + b'x')
        self.enterContext(patch('scriptneko.adapters.game_library_content.movie_catalog', return_value=catalog))

    def test_preview_link_range_and_pinned_replay(self):
        plan = dict(self.plan(), videos=True)
        preview = dict(selection_id=plan['selection_id'])
        self.check_schema('ContentSelection', preview)
        self.check_schema('Import', plan)
        result = self.client.post(BASE+'/content', json=preview)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json, dict(success=True, counts=dict(dialogue=1, image=1, video=1)))
        self.check_schema('ContentPreview', result.json)
        self.assertEqual(self.client.post(BASE+'/content', json=preview | {'path': 'fake.mp4'}).status_code, 400)
        self.assertEqual(self.client.post(BASE+'/content', json={'selection_id': uuid4().hex}).status_code, 404)
        self.assertEqual(self.client.post(BASE+'/content', json=preview, headers={'X-Forwarded-For': '1.2.3.4'}).status_code, 403)
        self.assertEqual(self.client.post(BASE+'/imports', json=plan | {'videos': 1}).status_code, 400)
        result = self.client.post(BASE+'/imports', json=plan)
        self.assertIn(result.status_code, (200, 202), result.json)
        completed = self.ready()
        self.assertEqual(len(completed['inspection']['sources']), 2)
        self.assertNotIn('Intro.mp4', str(completed))
        self.library.selections.clear()
        self.assertEqual(self.client.post(BASE+'/imports', json=plan).status_code, 200)
        self.assertEqual(self.client.post(BASE+'/imports', json=plan | {'videos': False}).status_code, 409)
        route = f"/api/v1/projects/{completed['project']['id']}/video-subtitles"
        result = self.client.get(route)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(len(result.json['videos']), 1, result.json)
        item = result.json['videos'][0]
        self.assertNotIn(str(self.game_root), str(item))
        self.assertEqual(item['name'], 'Movies/Intro.mp4')
        stream = self.client.get(item['url'], headers={'Range': 'bytes=1-7'})
        self.assertEqual(stream.status_code, 206)
        self.assertEqual(stream.data, VIDEO[1:8])
        with patch.object(self.runtime, 'direct_loopback', return_value=False):
            self.assertEqual(self.client.get(route).json['videos'], [])
            self.assertEqual(self.client.get(item['url']).status_code, 404)
        with patch('scriptneko.adapters.game_library_content.movie_catalog', return_value={}):
            self.assertEqual(self.client.get(item['url']).status_code, 404)
        self.video.write_bytes(VIDEO + b'x')
        self.assertEqual(self.client.get(route).json['videos'], [])
        self.assertEqual(self.client.get(item['url']).status_code, 404)

    def test_two_movies_in_one_container(self):
        from scriptneko.adapters.game_library_content import trusted_videos, validate_video_files
        from scriptneko.game_assets.contracts import GameAssetError
        clips = [VIDEO, VIDEO + b'end']
        data = b'head' + b'private'.join(clips) + b'trailer'
        (self.game_root / 'Movies' / 'pack.arc').write_bytes(data)
        rows = [dict(name=f'pack.arc/{i}.mp4', size=len(clip), fingerprint=sha256(clip).hexdigest(),
                     container='Movies/pack.arc', container_size=len(data), offset=offset)
                for i, (clip, offset) in enumerate(zip(clips, [4, len(VIDEO) + 11], strict=True))]
        with patch('scriptneko.adapters.game_library_content.movie_catalog', return_value={'88321': rows}):
            plan = self.plan() | {'videos': True}
            counts = self.client.post(BASE+'/content', json={'selection_id': plan['selection_id']})
            self.assertEqual(counts.json['counts']['video'], 2)
            result = self.client.post(BASE+'/imports', json=plan)
            self.assertIn(result.status_code, (200, 202), result.json)
            route = f"/api/v1/projects/{self.ready()['project']['id']}/video-subtitles"
            videos = self.client.get(route).json['videos']
            self.assertEqual(len(videos), 2)
            for video in videos:
                clip = clips[int(Path(video['name']).stem)]
                self.assertEqual(self.client.get(video['url']).data, clip)
                for span, part in [('0-3', clip[:4]), ('-5', clip[-5:]), ('250-999', clip[250:])]:
                    res = self.client.get(video['url'], headers={'Range': 'bytes=' + span})
                    self.assertEqual((res.status_code, res.data), (206, part))
            with patch.object(self.runtime, 'direct_loopback', return_value=False):
                self.assertEqual(self.client.get(route).json['videos'], [])
            source = self.service._load(self.operation)['local_source']
            source['video_files'][0]['offset'] += 1
            self.assertEqual(len(list(trusted_videos(source))), 1)
            source['video_files'][0]['offset'] = len(data)
            with self.assertRaises(GameAssetError):
                validate_video_files(source, plan)
            rows[0]['offset'] += 1
            self.assertEqual(self.client.get(videos[0]['url']).status_code, 404)

    def test_bink_library_preview_stays_local(self):
        raw = b'KB2j' + bytes(range(256))
        (self.game_root / 'Movies' / 'op.bk2').write_bytes(raw)
        row = dict(name='Movies/op.bk2', size=len(raw), fingerprint=sha256(raw).hexdigest(),
                   preview='bink2', type='video/x-bink')

        def preview(stream, target, limit):
            stream.seek(0)
            self.assertEqual(stream.read(), raw)
            target.write_bytes(VIDEO)

        with patch('scriptneko.adapters.game_library_content.movie_catalog', return_value={'88321': [row]}), \
                patch('scriptneko.adapters.bink_movie_preview.available', return_value=True) as ready, \
                patch('scriptneko.adapters.bink_movie_preview.convert_bink', side_effect=preview) as convert:
            plan = self.plan() | {'videos': True}
            counts = self.client.post(BASE+'/content', json={'selection_id': plan['selection_id']})
            self.assertEqual(counts.json['counts']['video'], 1)
            self.assertIn(self.client.post(BASE+'/imports', json=plan).status_code, (200, 202))
            route = f"/api/v1/projects/{self.ready()['project']['id']}/video-subtitles"
            video, = self.client.get(route).json['videos']
            self.assertEqual(video['fingerprint'], row['fingerprint'])
            response = self.client.get(video['url'], headers={'Range': 'bytes=3-20'})
            self.assertEqual((response.status_code, response.mimetype, response.data), (206, 'video/mp4', VIDEO[3:21]))
            self.assertEqual(self.client.get(video['url']).data, VIDEO)
            convert.assert_called_once()
            ready.return_value = False
            self.assertEqual(self.client.get(route).json['videos'], [])
            self.assertEqual(self.client.get(video['url']).status_code, 404)

    def test_failed_member_read_preserves_siblings_and_cancellation(self):
        from unittest.mock import Mock
        from scriptneko.game_assets.contracts import GameAssetError
        pin = sha256(VIDEO).hexdigest()
        file = ('Movies/Intro.mp4', len(VIDEO), pin)
        row = dict(name='bad.mp4', container_size=len(VIDEO), offset=0)
        selection = dict(source=dict(root=str(self.game_root), files=[]), profile=dict(sources=[]),
                         video_candidates=[(*file, row), file])
        member = Mock()
        member.read.side_effect = [VIDEO, GameAssetError('lineage', 'truncated')]
        with patch('scriptneko.adapters.game_library_content.movie_member', return_value=member):
            counts, clips = inspect_content(selection, lambda: None)
            self.assertEqual(counts['video'], 1)
            self.assertNotIn('member', clips[0])
            member.read.side_effect = [VIDEO]
            with self.assertRaisesRegex(GameAssetError, 'cancelled'):
                inspect_content(selection, Mock(side_effect=GameAssetError('lineage', 'cancelled')))

    def test_pinned_iga_member_and_changed_transport(self):
        from scriptneko.adapters.game_library_content import trusted_videos, validate_video_files
        from scriptneko.game_assets.contracts import GameAssetError
        from plugins.vn_innocent_grey.iga import MASK, encoded_block
        data = b'head' + encoded_block(VIDEO, MASK, 0) + b'end'
        (self.game_root / 'Movies' / 'video.iga').write_bytes(data)
        row = dict(name='video.iga/op.mp4', size=len(VIDEO), fingerprint=sha256(VIDEO).hexdigest(),
                   container='Movies/video.iga', container_size=len(data), offset=4,
                   storage='iga-video', container_hash=sha256(data).hexdigest())
        with patch('scriptneko.adapters.game_library_content.movie_catalog', return_value={'88321': [row]}):
            plan = self.plan() | {'videos': True}
            counts = self.client.post(BASE+'/content', json={'selection_id': plan['selection_id']})
            self.assertEqual(counts.json['counts']['video'], 1)
            self.assertIn(self.client.post(BASE+'/imports', json=plan).status_code, (200, 202))
            route = f"/api/v1/projects/{self.ready()['project']['id']}/video-subtitles"
            video, = self.client.get(route).json['videos']
            self.assertEqual(self.client.get(video['url'], headers={'Range': 'bytes=247-260'}).data,
                             VIDEO[247:261])
            self.assertEqual(self.client.get(video['url']).data, VIDEO)
            source = self.service._load(self.operation)['local_source']
            with patch('scriptneko.adapters.video_subtitle_media.storage_available', return_value=False):
                self.assertEqual(self.client.get(route).json['videos'], [])
                self.assertEqual(self.client.get(video['url']).status_code, 404)
            source['video_files'][0]['storage'] = 'unknown'
            self.assertFalse(list(trusted_videos(source)))
            with self.assertRaises(GameAssetError):
                validate_video_files(source, plan)
            row['container_hash'] = '0'*64
            self.assertEqual(self.client.get(video['url']).status_code, 404)

    def test_opt_out_and_changing_selection(self):
        plan = self.plan()
        self.assertEqual(self.client.post(BASE+'/content', json={'selection_id': plan['selection_id']}).json['counts']['video'], 1)
        self.video.write_bytes(b'changed')
        self.assertEqual(self.client.post(BASE+'/imports', json=plan | {'videos': True}).status_code, 409)
        result = self.client.post(BASE+'/imports', json=plan | {'videos': False})
        self.assertIn(result.status_code, (200, 202), result.json)
        completed = self.ready()
        job = self.service._load(self.operation)
        self.assertNotIn('video_files', job['local_source'])
        self.assertIs(job['intent']['videos'], False)
        route = f"/api/v1/projects/{completed['project']['id']}/video-subtitles"
        self.assertEqual(self.client.get(route).json['videos'], [])
        self.assertEqual(self.client.post(BASE+'/imports', json=plan).status_code, 409)

    def test_browser_freezes_choice(self):
        route = '/api/v1/game-assets/imports'
        plan = self.values | {'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        self.assertEqual(self.client.post(route, json=dict(plan, videos='false')).status_code, 400)
        self.assertEqual(self.client.post(route, json=dict(plan, videos=False)).status_code, 202)
        self.assertIs(self.service._load(self.operation)['intent']['videos'], False)
        self.assertEqual(self.client.post(route, json=dict(plan, videos=True)).status_code, 409)

    def test_only_approved_installation_entries_are_probed(self):
        self.installation.store_id = '88322'
        plan = self.plan()
        with patch('scriptneko.adapters.game_library_content.open_readonly',
                   side_effect=AssertionError('unexpected media access')):
            result = self.client.post(BASE+'/content', json={'selection_id': plan['selection_id']})
        self.assertEqual(result.json['counts'], dict(dialogue=1, image=1, video=0))
        denied = self.client.post(BASE+'/content', headers={'X-CSRF-Token': 'wrong'},
                                  json={'selection_id': plan['selection_id']})
        self.assertEqual(denied.status_code, 403)

    def test_package_mixed_counts_and_video_deduplication(self):
        from scriptneko.game_library.paths import open_readonly, file_identity
        with open_readonly(self.game_root, 'Movies/Intro.mp4') as f:
            before = dict(file_identity(f))
        raw = dict(name='Intro.mp4', relative_path='Movies/Intro.mp4', identity=before,
                   size=len(VIDEO), sha256=sha256(VIDEO).hexdigest())
        selection = dict(
            source=dict(files=[raw], root=str(self.game_root)),
            profile=dict(sources=[
                dict(name='many', package={}, rules=[{'kind': 'dialogue'}, {'kind': 'image'}, {'kind': 'image'}],
                     files=[dict(name='foo'), dict(name='bar')]),
                dict(name='Intro.mp4', sha256=raw['sha256'], rules=[{'kind': 'passthrough'}]),
            ]),
            video_candidates=[('Movies/Intro.mp4', len(VIDEO), raw['sha256'])],
        )
        self.assertEqual(inspect_content(selection, lambda: None), (dict(dialogue=2, image=2, video=1), []))

