"""Real disposable graphic versions, fake picker and process: no EXE is run."""
from concurrent.futures import Future
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest.mock import Mock, patch
from uuid import uuid4

from PIL import Image

import test_plugin_app as fixture
from scriptneko.adapters.local_graphic_editor import LocalGraphicEditor, launch_image
from scriptneko.services.edits import Actor, EditError


def png(color):
    output=BytesIO()
    Image.new('RGBA',(12,8),color).save(output,'PNG')
    return output.getvalue()


class DeferredExecutor:
    def __init__(self):
        self.pending=[]
    def submit(self,function,*args):
        future=Future()
        self.pending.append((function,args,future))
        return future
    def run(self):
        function,args,future=self.pending.pop(0)
        try:
            future.set_result(function(*args))
        except BaseException as error:
            future.set_exception(error)
            raise


class LocalGraphicEditorTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.project=fixture.project_id()
        fixture.set_project_features('Fixture',allow_graphics=True)
        self.graphics=self.runtime.project_graphics
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.program=self.root/'editor.exe'
        self.program.write_bytes(b'INERT TEST EXECUTABLE')
        self.picker=Mock(return_value=self.program)
        self.picker.capture_context.return_value=object()
        self.launcher=Mock()
        self.executor=DeferredExecutor()
        self.admin_allowed=True
        self.clock=1000000.0
        self.red,self.blue=png('red'),png('blue')
        self.created=self.graphics.import_asset(Actor(1),self.project,
            {'operation_id':uuid4().hex,'name':'original.png'},BytesIO(self.red),'original.png')
        self.owner=self.make()
        self.addCleanup(self.owner.stop)

    @contextmanager
    def executable(self,path):
        path=Path(path)
        yield path,dict(path=str(path),identity={'file':1},sha256=sha256(path.read_bytes()).hexdigest())

    def authorize(self,actor,project):
        if not self.admin_allowed or actor!=1:
            raise EditError('forbidden','Local admin required')

    def make(self):
        return LocalGraphicEditor(self.root/'private',graphics=self.graphics,authorize=self.authorize,
            picker=self.picker,launcher=self.launcher,executable=self.executable,
            executor=self.executor,supported=True,clock=lambda:self.clock)

    def selected(self):
        operation=uuid4().hex
        receipt=self.owner.select(1,self.project,operation)
        self.assertEqual(receipt['state'],'selecting')
        self.executor.run()
        self.assertEqual(self.owner.status(1,self.project,operation)['state'],'selected')
        return operation

    def command(self):
        graphic=self.graphics.read(Actor(1),self.project,self.created['graphic']['id'])['graphic']
        return dict(operation_id=uuid4().hex,graphic_id=graphic['id'],version_id=graphic['current_source_version_id'],
            expected_graphic_revision=graphic['revision'],expected_source_version_id=graphic['current_source_version_id'])

    def opened(self):
        self.selected()
        command=self.command()
        self.assertEqual(self.owner.open(1,self.project,command)['state'],'opening')
        self.executor.run()
        receipt=self.owner.status(1,self.project,command['operation_id'])
        self.assertEqual(receipt['state'],'opened',receipt)
        return command, self.launcher.call_args.args[1]

    def import_now(self,command):
        operation=uuid4().hex
        receipt=self.owner.import_saved(1,self.project,command['operation_id'],operation)
        self.assertEqual(receipt['state'],'importing')
        self.executor.run()
        return self.owner.status(1,self.project,operation)

    def error(self,code,function):
        with self.assertRaises(EditError) as caught:
            function()
        self.assertEqual(caught.exception.code,code)

    def test_private_copy_explicit_import_preserves_original_and_normal_review_rules(self):
        command,path=self.opened()
        self.assertEqual(path.read_bytes(),self.red)
        self.assertTrue(path.is_relative_to(self.root/'private'/'copies'))
        self.assertEqual(self.launcher.call_args.args[0],self.program)
        receipt=self.owner.status(1,self.project,command['operation_id'])
        self.assertNotIn(str(self.root),json.dumps(receipt))
        self.assertEqual(receipt['program'],{'filename':'editor.exe'})
        path.write_bytes(self.blue)
        imported=self.import_now(command)
        self.assertEqual(imported['state'],'imported',imported)
        version=self.graphics.version(Actor(1),self.project,command['graphic_id'],imported['version_id'])['version']
        self.assertEqual(version['kind'],'localized')
        self.assertEqual(version['locale'],'pl')
        self.assertEqual(version['source_version_id'],command['expected_source_version_id'])
        self.assertNotEqual(version['review_state'],'approved')
        self.assertEqual(self.graphics.image(Actor(1),self.project,command['graphic_id'],command['version_id'],'download')[0],self.red)
        self.assertEqual(self.graphics.image(Actor(1),self.project,command['graphic_id'],version['id'],'download')[0],self.blue)
        self.assertFalse(path.exists())
        self.assertEqual(self.owner.import_saved(1,self.project,command['operation_id'],imported['operation_id']),imported)
        self.assertEqual(self.graphics.versions(Actor(1),self.project,command['graphic_id'])['total'],2)
        self.error('operation_conflict',lambda:self.owner.import_saved(1,self.project,command['operation_id'],uuid4().hex))

    def test_selection_open_receipts_replay_without_new_native_gestures(self):
        operation=self.selected()
        prior=self.owner.status(1,self.project,operation)
        self.assertEqual(self.owner.select(1,self.project,operation),prior)
        self.picker.assert_called_once()
        command=self.command()
        self.owner.open(1,self.project,command)
        self.executor.run()
        result=self.owner.open(1,self.project,command)
        self.assertEqual(result['state'],'opened')
        self.launcher.assert_called_once()
        self.error('operation_conflict',lambda:self.owner.open(1,self.project,command|{'version_id':uuid4().hex}))

    def test_cancelled_selection_never_starts_any_program(self):
        self.picker.return_value=None
        operation=uuid4().hex
        self.owner.select(1,self.project,operation)
        self.executor.run()
        self.assertEqual(self.owner.status(1,self.project,operation)['state'],'cancelled')
        self.assertIsNone(self.owner.overview(1,self.project)['program'])
        self.launcher.assert_not_called()

    def test_program_change_and_graphic_cas_are_checked_before_launch(self):
        self.selected()
        self.program.write_bytes(b'REPLACED')
        command=self.command()
        self.owner.open(1,self.project,command)
        self.executor.run()
        self.assertEqual(self.owner.status(1,self.project,command['operation_id'])['error']['code'],'program_changed')
        self.launcher.assert_not_called()
        self.selected()
        command=self.command()
        self.owner.open(1,self.project,command)
        self.graphics.update(Actor(1),self.project,command['graphic_id'],dict(operation_id=uuid4().hex,expected_revision=command['expected_graphic_revision'],name='Changed'))
        self.executor.run()
        self.assertEqual(self.owner.status(1,self.project,command['operation_id'])['error']['code'],'conflict')
        self.launcher.assert_not_called()

    def test_worker_rechecks_authority_after_picker_and_before_open(self):
        self.selected()
        command=self.command()
        self.owner.open(1,self.project,command)
        self.admin_allowed=False
        self.executor.run()
        self.admin_allowed=True
        self.assertEqual(self.owner.status(1,self.project,command['operation_id'])['error']['code'],'forbidden')
        self.launcher.assert_not_called()
        self.error('forbidden',lambda:self.owner.overview(2,self.project))

    def test_invalid_or_unchanged_attempt_allows_corrected_explicit_new_import(self):
        command,path=self.opened()
        unchanged=self.import_now(command)
        self.assertEqual(unchanged['error']['code'],'unchanged')
        path.write_bytes(b'not a png')
        invalid=self.import_now(command)
        self.assertEqual(invalid['error']['code'],'invalid')
        path.write_bytes(self.blue)
        valid=self.import_now(command)
        self.assertEqual(valid['state'],'imported',valid)
        self.assertEqual(self.graphics.versions(Actor(1),self.project,command['graphic_id'])['total'],2)

    def test_concurrent_graphic_change_rejects_stale_import_without_version(self):
        command,path=self.opened()
        path.write_bytes(self.blue)
        self.graphics.update(Actor(1),self.project,command['graphic_id'],dict(operation_id=uuid4().hex,expected_revision=command['expected_graphic_revision'],name='Edited elsewhere'))
        receipt=self.import_now(command)
        self.assertEqual(receipt['state'],'failed')
        self.assertEqual(receipt['error']['code'],'conflict')
        self.assertEqual(self.graphics.versions(Actor(1),self.project,command['graphic_id'])['total'],1)
        self.assertTrue(path.exists())

    def test_restart_preserves_at_most_once_open_and_resumes_exact_uncertain_import(self):
        command,path=self.opened()
        path.write_bytes(self.blue)
        real=self.graphics.upload_version
        def committed_then_interrupted(*args,**kwargs):
            real(*args,**kwargs)
            raise sqlite3.OperationalError('simulated private ledger interruption')
        operation=uuid4().hex
        self.owner.import_saved(1,self.project,command['operation_id'],operation)
        with patch.object(self.graphics,'upload_version',side_effect=committed_then_interrupted):
            self.executor.run()
        self.assertEqual(self.owner.status(1,self.project,operation)['state'],'uncertain')
        self.error('operation_conflict',lambda:self.owner.import_saved(1,self.project,command['operation_id'],uuid4().hex))
        path.write_bytes(png('green'))
        restarted=self.make()
        self.addCleanup(restarted.stop)
        self.assertEqual(restarted.open(1,self.project,command)['state'],'opened')
        self.assertEqual(restarted.import_saved(1,self.project,command['operation_id'],operation)['state'],'importing')
        self.executor.run()
        receipt=restarted.status(1,self.project,operation)
        self.assertEqual(receipt['state'],'imported',receipt)
        self.assertEqual(self.graphics.image(Actor(1),self.project,command['graphic_id'],receipt['version_id'],'download')[0],self.blue)
        self.assertEqual(self.graphics.versions(Actor(1),self.project,command['graphic_id'])['total'],2)
        self.launcher.assert_called_once()

    def test_restart_never_repeats_unconfirmed_open(self):
        self.selected()
        command=self.command()
        self.owner.open(1,self.project,command)
        self.executor.pending.clear()  # Simulate stop before queued work ran.
        restarted=self.make()
        self.addCleanup(restarted.stop)
        self.assertEqual(restarted.open(1,self.project,command)['state'],'uncertain')
        self.launcher.assert_not_called()

    def test_restart_before_import_snapshot_proves_no_write_and_allows_new_attempt(self):
        command,path=self.opened()
        path.write_bytes(self.blue)
        interrupted=uuid4().hex
        self.owner.import_saved(1,self.project,command['operation_id'],interrupted)
        self.executor.pending.clear()  # No snapshot and no canonical call.
        restarted=self.make()
        self.addCleanup(restarted.stop)
        self.assertEqual(restarted.status(1,self.project,interrupted)['state'],'failed')
        self.assertEqual(self.graphics.versions(Actor(1),self.project,command['graphic_id'])['total'],1)
        operation=uuid4().hex
        self.assertEqual(restarted.import_saved(1,self.project,command['operation_id'],operation)['state'],'importing')
        self.executor.run()
        self.assertEqual(restarted.status(1,self.project,operation)['state'],'imported')
        self.assertEqual(self.graphics.versions(Actor(1),self.project,command['graphic_id'])['total'],2)

    def test_spawned_open_with_ledger_failure_stays_uncertain_and_never_respawns(self):
        self.selected()
        command=self.command()
        self.owner.open(1,self.project,command)
        update=self.owner._update
        def interrupted(operation,**values):
            if values.get('state')=='opened':
                raise sqlite3.OperationalError('simulated receipt interruption after successful spawn')
            return update(operation,**values)
        with patch.object(self.owner,'_update',side_effect=interrupted):
            self.executor.run()
        receipt=self.owner.status(1,self.project,command['operation_id'])
        self.assertEqual(receipt['state'],'uncertain')
        self.assertEqual(self.owner.open(1,self.project,command),receipt)
        self.launcher.assert_called_once()

    def test_uncertain_discard_reconciles_same_id_without_touching_original(self):
        command,path=self.opened()
        operation=uuid4().hex
        self.owner.discard(1,self.project,command['operation_id'],operation)
        update=self.owner._update
        def interrupted(selected,**values):
            if selected==operation and values.get('state')=='discarded':
                raise RuntimeError('interrupted private receipt')
            return update(selected,**values)
        with patch.object(self.owner,'_update',side_effect=interrupted):
            self.executor.run()
        self.assertEqual(self.owner.status(1,self.project,operation)['state'],'uncertain')
        self.assertFalse(path.exists())
        self.assertEqual(self.owner.discard(1,self.project,command['operation_id'],operation)['state'],'discarding')
        self.executor.run()
        self.assertEqual(self.owner.status(1,self.project,operation)['state'],'discarded')
        self.assertEqual(self.graphics.image(Actor(1),self.project,command['graphic_id'],command['version_id'],'download')[0],self.red)

    def test_discard_is_explicit_idempotent_and_import_does_not_follow_it(self):
        command,path=self.opened()
        operation=uuid4().hex
        self.assertEqual(self.owner.discard(1,self.project,command['operation_id'],operation)['state'],'discarding')
        self.error('busy',lambda:self.owner.import_saved(1,self.project,command['operation_id'],uuid4().hex))
        self.executor.run()
        self.assertFalse(path.exists())
        self.assertEqual(self.owner.discard(1,self.project,command['operation_id'],operation)['state'],'discarded')
        self.error('state',lambda:self.owner.import_saved(1,self.project,command['operation_id'],uuid4().hex))
        self.assertEqual(self.graphics.image(Actor(1),self.project,command['graphic_id'],command['version_id'],'download')[0],self.red)

    def test_expired_abandoned_copies_are_removed_without_touching_other_files(self):
        command,path=self.opened()
        unrelated=path.parent/'user-project.psd'
        unrelated.write_bytes(b'OTHER EDITOR FILE')
        self.clock+=8*24*60*60
        operation=uuid4().hex
        self.owner.select(1,self.project,operation)
        self.assertFalse(path.exists())
        self.assertEqual(unrelated.read_bytes(),b'OTHER EDITOR FILE')
        self.assertEqual(self.owner.status(1,self.project,command['operation_id'])['error']['code'],'expired')
        self.executor.run()

    def test_shell_disabled_and_only_fixed_image_argument_and_safe_environment(self):
        program=self.root/'Program Files'/'Editor $(literal)'/'editor.exe'
        image=self.root/'private image;still-one-argument.png'
        with patch('scriptneko.adapters.local_graphic_editor.subprocess.Popen') as popen:
            with patch.dict('os.environ',{'FAKE_SECRET_API_KEY':'do not inherit'}):
                launch_image(program,image)
        args,kwargs=popen.call_args
        self.assertEqual(args[0],[str(program),str(image)])
        self.assertFalse(kwargs['shell'])
        self.assertNotIn('FAKE_SECRET_API_KEY',kwargs['env'])
        self.assertEqual(kwargs['executable'],args[0][0])
