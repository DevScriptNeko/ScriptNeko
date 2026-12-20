"""Resume uses only authorized exact normal image-import receipts."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import time
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_graphic_capacity as capacity_fixture
import test_plugin_app as host_fixture
import test_game_asset_imports as native_fixture
from test_game_asset_workspace import archive,png
from scriptneko.adapters.persistence.project_graphics import ProjectGraphicsRepository
from scriptneko.game_assets.workspace import load_workspace
from scriptneko.services.edits import Actor, EditError


class GraphicImportReceiptTests(TestCase):
    def setUp(self):
        self.host = capacity_fixture.GraphicCapacityTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.service, self.project = self.host.service, self.host.project
        self.actor, self.prepared = self.host.actor, self.host.red
        self.values = {'operation_id':uuid4().hex,'name':'avatar.png','game_path':'images/avatar.png','category':'native'}
        with self.service.work(write=True) as work:
            self.receipt = self.service.import_asset_prepared_in_work(work,self.actor,self.project,self.values,self.prepared)
            work.commit()

    def lookup(self, *, values=None, actor=None, project=None, filename=None, source_digest=None):
        with self.service.work() as work:
            return self.service.import_asset_receipt_in_work(work,actor or self.actor,project or self.project,
                values or self.values,filename=filename or self.prepared['filename'],
                source_digest=source_digest or self.prepared['sha256'])

    def test_exact_committed_receipt_needs_no_image_decoder(self):
        with patch.object(self.service.images,'prepare',side_effect=AssertionError('Receipt decoded a PNG')):
            self.assertEqual(self.lookup(),self.receipt)
            self.assertEqual(self.lookup(filename='  red.png  '),self.receipt)

    def test_absent_receipt_never_creates_an_asset_or_grants_a_prepare_bypass(self):
        self.assertIsNone(self.lookup(values=self.values | {'operation_id':uuid4().hex}))
        with self.service.work() as work:
            self.assertEqual(self.host.usage(work),(1,self.prepared['size'],self.prepared['size']))

    def test_changed_filename_digest_and_metadata_fail_exact_fingerprint(self):
        for changed in ({'filename':'changed.png'},{'source_digest':'a'*64},
                        {'values':self.values | {'game_path':'images/changed.png'}},
                        {'values':self.values | {'name':'changed.png'}}):
            with self.subTest(change=changed),self.assertRaises(EditError) as rejected:
                self.lookup(**changed)
            self.assertEqual(rejected.exception.code,'operation_conflict')

    def test_unauthorized_actor_and_missing_project_are_denied_before_receipt_lookup(self):
        for changed,code in (({'actor':Actor(2)},'forbidden'),({'project':uuid4().hex},'not_found')):
            with patch.object(ProjectGraphicsRepository,'receipt',side_effect=AssertionError('Unauthorized receipt lookup')):
                with self.assertRaises(EditError) as rejected:
                    self.lookup(**changed)
            self.assertEqual(rejected.exception.code,code)

    def test_authorized_other_project_cannot_reuse_the_same_operation(self):
        other = uuid4().hex
        self.host.fixture.conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES(?,?,?,?)',
            (other,'OtherCapacity','othercapacity',json.dumps(self.host.fixture.metadata | {'folder':'OtherCapacity','allow_graphics':True})))
        self.host.fixture.conn.commit()
        with self.assertRaises(EditError) as rejected:
            self.lookup(project=other)
        self.assertEqual(rejected.exception.code,'operation_conflict')

    def test_invalid_digest_and_unknown_fields_share_normal_command_validation(self):
        for changed in ({'source_digest':'not-a-digest'},{'values':self.values | {'skip_validation':True}}):
            with self.assertRaises(EditError) as rejected:
                self.lookup(**changed)
            self.assertEqual(rejected.exception.code,'invalid')

    def test_a_separate_read_work_cannot_see_an_uncommitted_import_receipt(self):
        values = self.values | {'operation_id':uuid4().hex}
        with self.service.work(write=True) as work:
            self.service.import_asset_prepared_in_work(work,self.actor,self.project,values,self.prepared)
            self.assertIsNone(self.lookup(values=values))
        self.assertIsNone(self.lookup(values=values))


class NativePublishedFrameResumeTests(host_fixture.AppTestCase):
    setUp = native_fixture.NativeImportTests.setUp
    post = native_fixture.NativeImportTests.post
    ready = native_fixture.NativeImportTests.ready

    def imported(self):
        response = self.post()
        self.assertEqual(response.status_code,202,response.json)
        result = self.ready()
        deadline = time.monotonic()+3
        while self.operation in self.service.running and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertNotIn(self.operation,self.service.running)
        return result

    def resume(self):
        job = self.service._load(self.operation)
        job.update(state='preparing',error=None)
        self.service._save(job)
        self.service.status(1,self.operation)
        return self.ready()

    def test_resume_reuses_committed_mapping_when_the_ephemeral_png_is_missing(self):
        original = self.imported()
        directory = self.service._directory(self.operation)
        workspace = load_workspace(directory/'workspace')
        frame = next(item for item in workspace.manifest['assets'] if item['kind']=='image')['frames'][0]
        publication = json.loads((directory/'publication.json').read_text(encoding='utf-8'))
        (workspace.root/frame['image_path']).unlink()
        with patch.object(self.runtime.project_graphics.images,'prepare',side_effect=AssertionError('Published PNG decoded during resume')):
            restored = self.resume()
        self.assertEqual(restored['project']['id'],original['project']['id'])
        self.assertEqual(json.loads((directory/'publication.json').read_text(encoding='utf-8')),publication)
        with self.runtime.project_graphics.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphics WHERE project_id=?',(original['project']['id'],)).fetchone()[0],1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions WHERE project_id=?',(original['project']['id'],)).fetchone()[0],1)

    def test_resume_cannot_substitute_a_changed_native_frame_digest_for_a_saved_receipt(self):
        self.imported()
        directory = self.service._directory(self.operation)
        workspace = load_workspace(directory/'workspace')
        manifest = deepcopy(workspace.manifest)
        frame = next(item for item in manifest['assets'] if item['kind']=='image')['frames'][0]
        frame['png_sha256']='a'*64
        (workspace.root/'workspace.json').write_text(json.dumps(manifest),encoding='utf-8')
        job=self.service._load(self.operation)
        job.update(state='preparing',error=None)
        self.service._save(job)
        with patch.object(self.runtime.project_graphics.images,'prepare',side_effect=AssertionError('Mismatching receipt reached decoder')):
            self.service.status(1,self.operation)
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                result=self.service.status(1,self.operation)
                if result['state']=='failed':
                    break
                time.sleep(.02)
        self.assertEqual(result['state'],'failed',result)
        self.assertEqual(result['error']['code'],'operation_conflict')

    def test_larger_prefetch_keeps_transaction_byte_limit_and_all_individual_receipts(self):
        from scriptneko.adapters import native_graphic_capacity as capacity
        image = png('red')
        self.inputs['image.int'] = archive({f'layer-{index:03}.hg3': image for index in range(67)})
        sources = tuple(replace(s, sha256=sha256(self.inputs[s.name]).hexdigest()) for s in self.profile.sources)
        profile = replace(self.profile, profile_id='fixture:prefetch', sources=sources)
        self.runtime.game_assets.register_game_profile(profile)
        self.values['profile_id'] = profile.profile_id
        limit = 5 * len(image)
        with patch.object(capacity, 'image_workers', return_value=(8,8)), patch.object(
                capacity, 'PUBLISH_BATCH_BYTES', limit), patch.object(
                capacity, 'require_disk', wraps=capacity.require_disk) as disk:
            ready = self.imported()
        batches = [call.args[1:] for call in disk.call_args_list if call.kwargs.get('batch')]
        self.assertEqual(batches, [(limit,5)] * 13 + [(len(image) * 2,2)])
        directory = self.service._directory(self.operation)
        images = json.loads((directory / 'publication.json').read_text(encoding='utf-8'))['images']
        self.assertEqual(len({entry['graphic_id'] for entry in images.values()}), 67)
        with self.runtime.project_graphics.work() as work:
            for table, count in (('project_graphic_versions', 67), ('project_graphic_blobs', 1)):
                self.assertEqual(work.connection.execute('SELECT count(*) FROM ' + table + ' WHERE project_id=?',
                    (ready['project']['id'],)).fetchone()[0], count)

    def test_long_import_batches_small_pngs_and_persists_every_receipt(self):
        from scriptneko.adapters import native_graphic_capacity as capacity
        image = png('red')
        self.inputs['image.int'] = archive({f'layer-{index:03}.hg3': image for index in range(512)})
        sources = tuple(replace(s, sha256=sha256(self.inputs[s.name]).hexdigest()) for s in self.profile.sources)
        profile = replace(self.profile, profile_id='fixture:long', sources=sources)
        self.runtime.game_assets.register_game_profile(profile)
        self.values['profile_id'] = profile.profile_id
        with patch.object(capacity, 'image_workers', return_value=(4, 4)), patch.object(
                capacity, 'require_disk', wraps=capacity.require_disk) as disk:
            ready = self.imported()
        batches = [c.args[2] for c in disk.call_args_list if c.kwargs.get('batch')]
        # One distinct PNG enters storage first, followed by every version.
        self.assertEqual(batches, [1] + [96] * 5 + [32])
        with self.runtime.project_graphics.work() as work:
            for table, count in (('project_graphic_versions', 512), ('project_graphic_blobs', 1)):
                self.assertEqual(work.connection.execute('SELECT count(*) FROM ' + table + ' WHERE project_id=?',
                    (ready['project']['id'],)).fetchone()[0], count)
        with patch.object(self.runtime.project_graphics.images, 'prepare') as prepare:
            self.assertEqual(self.resume()['project']['id'], ready['project']['id'])
            prepare.assert_not_called()

    def test_partial_publish_resume_skips_only_committed_frames_and_prepares_new_frame(self):
        self.inputs['image.int']=archive({f'layer-{number:03}.hg3':png('red') for number in range(33)})
        sources=tuple(replace(source,sha256=sha256(self.inputs[source.name]).hexdigest()) for source in self.profile.sources)
        profile=replace(self.profile,profile_id='fixture:many',sources=sources)
        self.runtime.game_assets.register_game_profile(profile)
        self.values['profile_id']=profile.profile_id
        original=self.runtime.project_graphics.import_asset_prepared_in_work
        calls=[]
        def crash_on_second_batch(*args,**kwargs):
            calls.append(True)
            if len(calls)==33:
                raise RuntimeError('synthetic crash after the first committed batch')
            return original(*args,**kwargs)
        with patch.object(self.runtime.project_graphics,'import_asset_prepared_in_work',side_effect=crash_on_second_batch):
            response=self.post()
            self.assertEqual(response.status_code,202,response.json)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                failed=self.service.status(1,self.operation)
                if failed['state']=='failed':
                    break
                time.sleep(.02)
        self.assertEqual(failed['state'],'failed',failed)
        project_id=failed['project']['id']
        # Intent, workspace and project must retain the same frozen language
        # pair. Refuse a changed project pair before decoding or publishing;
        # restoring that exact binding permits receipt-based recovery.
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(project_id, {'source_locale': 'ja'})
            work.commit()
        with self.runtime.project_graphics.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphics WHERE project_id=?',(project_id,)).fetchone()[0],32)
        directory=self.service._directory(self.operation)
        workspace=load_workspace(directory/'workspace')
        frames=[frame for item in workspace.manifest['assets'] if item['kind']=='image' for frame in item['frames']]
        for frame in frames[:32]:
            (workspace.root/frame['image_path']).unlink()
        job=self.service._load(self.operation)
        job.update(state='preparing',error=None)
        self.service._save(job)
        with patch.object(self.runtime.project_graphics.images,'prepare',side_effect=AssertionError('Mismatched language binding reached decoder')):
            self.service.status(1,self.operation)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                rejected=self.service.status(1,self.operation)
                if rejected['state']=='failed':
                    break
                time.sleep(.02)
        self.assertEqual(rejected['state'],'failed',rejected)
        self.assertEqual(rejected['error']['code'],'lineage')
        with self.runtime.project_graphics.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphics WHERE project_id=?',(project_id,)).fetchone()[0],32)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions WHERE project_id=?',(project_id,)).fetchone()[0],32)
        with self.runtime.project_work(write=True) as work:
            work.projects.patch(project_id, {'source_locale': 'en'})
            work.commit()
        prepare=self.runtime.project_graphics.images.prepare
        with patch.object(self.runtime.project_graphics.images,'prepare',wraps=prepare) as observed:
            ready=self.resume()
        self.assertEqual(observed.call_count,1)
        self.assertEqual(ready['project']['id'],project_id)
        self.assertEqual(len(json.loads((directory/'publication.json').read_text(encoding='utf-8'))['images']),33)
        with self.runtime.project_graphics.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphics WHERE project_id=?',(project_id,)).fetchone()[0],33)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_graphic_versions WHERE project_id=?',(project_id,)).fetchone()[0],33)
            self.assertEqual({row[0] for row in work.connection.execute('SELECT DISTINCT locale FROM project_graphic_versions WHERE project_id=?', (project_id,))}, {'en'})
