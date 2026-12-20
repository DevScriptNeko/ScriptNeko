"""Process operations: fixtures only; never replace the test runner or live server."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import unittest
import uuid
import test_plugin_app as fixture
from scriptneko.adapters.process_control import RuntimeProcessControl, SourceRestartScheduler
from scriptneko.services.projects import ProjectError

BASE='/api/v1/operations/'


class Scenarios:
    def setUp(self):
        self.runtime=fixture.application._get_current_object()
        self.app=self.runtime.app
        self.app.config['SCRIPTNEKO_PROFILE']=self.profile
        self.client=self.app.test_client();fixture.authenticate(self.client)
        self.control=self.runtime.process_control
        self.scheduled=[]

    def command(self):
        return dict(instance_id=self.control.instance_id,operation_id=uuid.uuid4().hex)

    def enable(self):
        self.control.install_scheduler(lambda failed:self.scheduled.append(failed))

    def test_read_is_admin_only_no_cookie_and_no_private_configuration(self):
        self.runtime.config.update({'default_project_prompt':'synthetic-private'})
        result=self.client.get(BASE+'process')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json,dict(instance_id=self.control.instance_id,ready=False,restart_available=False,restart=None))
        self.assertNotIn('synthetic-private',result.text)
        self.assertEqual(result.headers['Cache-Control'],'no-store')
        self.assertFalse(result.headers.getlist('Set-Cookie'))
        for admin,status in [(False,403),(None,401)]:
            client=self.app.test_client()
            if admin is not None: fixture.authenticate(client,admin=admin)
            self.assertEqual(client.get(BASE+'process').status_code,status)
            self.assertEqual(client.post(BASE+'restart',json=self.command()).status_code,status)

    def test_external_supervisor_denial_has_no_receipt(self):
        response=self.client.post(BASE+'restart',json=self.command())
        self.assertEqual(response.status_code,409,response.json)
        self.assertIsNone(self.control.read()['restart'])
        self.assertEqual(self.client.post('/admin/restart',json={}).status_code,404)

    def test_restart_receipt_and_duplicate_request_schedule_once(self):
        self.enable();command=self.command()
        first=self.client.post(BASE+'restart',json=command)
        self.assertEqual(first.status_code,200,first.json)
        self.assertEqual(first.json,dict(success=True,**command,state='accepted',replayed=False))
        second=self.client.post(BASE+'restart',json=command)
        self.assertTrue(second.json['replayed'])
        self.assertEqual(len(self.scheduled),1)
        self.assertEqual(self.client.get(BASE+'process').json['restart'],dict(operation_id=command['operation_id'],state='accepted'))
        self.assertEqual(self.client.post(BASE+'restart',json=self.command()).status_code,409)
        self.assertEqual(len(self.scheduled),1)

    def test_changed_process_rejects_old_command_even_with_same_operation(self):
        self.enable();command=self.command()
        other=RuntimeProcessControl(lambda:True)
        other.install_scheduler(lambda failed:self.fail('old command must not schedule'))
        with patch.object(self.runtime.process_operations,'control',other):
            response=self.client.post(BASE+'restart',json=command)
            self.assertEqual(response.status_code,409)
            self.assertNotEqual(self.client.get(BASE+'process').json['instance_id'],command['instance_id'])

    def test_scheduler_failure_is_redacted_and_never_retried(self):
        def schedule(failed):
            raise OSError('synthetic-private')
        self.control.install_scheduler(schedule)
        command=self.command()
        first=self.client.post(BASE+'restart',json=command)
        self.assertEqual(first.json['state'],'failed')
        self.assertNotIn('synthetic-private',first.text)
        self.assertTrue(self.client.post(BASE+'restart',json=command).json['replayed'])
        self.assertEqual(self.client.get(BASE+'process').json['restart']['state'],'failed')

    def test_async_launcher_failure_and_lost_ack_preserve_receipt(self):
        self.enable();command=self.command();original=self.control.restart
        def lost(*args):
            original(*args)
            raise OSError('synthetic-private')
        with patch.object(self.control,'restart',side_effect=lost):
            result=self.client.post(BASE+'restart',json=command)
            self.assertEqual(result.status_code,503)
            self.assertNotIn('synthetic-private',result.text)
        self.assertTrue(self.client.post(BASE+'restart',json=command).json['replayed'])
        self.assertEqual(len(self.scheduled),1)
        self.scheduled[0]()
        self.assertEqual(self.client.get(BASE+'process').json['restart']['state'],'failed')

    def test_validation_csrf_origin_query_and_bounds(self):
        self.enable()
        for command in [{},[],None,{**self.command(),'extra':1},{**self.command(),'instance_id':'x'},
                        {**self.command(),'operation_id':'x'},{**self.command(),'operation_id':True}]:
            self.assertEqual(self.client.post(BASE+'restart',json=command).status_code,400)
        for headers in [{'X-CSRF-Token':''},{'Origin':'https://elsewhere.invalid'},{'Sec-Fetch-Site':'cross-site'}]:
            self.assertEqual(self.client.post(BASE+'restart',json=self.command(),headers=headers).status_code,403)
        self.assertEqual(self.client.get(BASE+'process?x=1').status_code,400)
        self.assertEqual(self.client.post(BASE+'restart?x=1',json=self.command()).status_code,400)
        self.assertEqual(self.client.post(BASE+'restart',data='x'*2049,content_type='application/json').status_code,413)
        self.assertEqual(self.scheduled,[])

    def test_authority_is_rechecked_before_scheduling_and_replay(self):
        self.enable();command=self.command()
        original=self.runtime.process_operations.restart
        def revoked(uid,stamp,token,body):
            from scriptneko.services.sessions import digest
            with self.runtime.sessions.work(write=True) as work:
                work.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE token_hash=?',(digest(token),))
                work.commit()
            return original(uid,stamp,token,body)
        with patch.object(self.runtime.process_operations,'restart',side_effect=revoked):
            self.assertEqual(self.client.post(BASE+'restart',json=command).status_code,401)
        self.assertEqual(self.scheduled,[])
        fixture.authenticate(self.client)
        self.assertEqual(self.client.post(BASE+'restart',json=command).status_code,200)
        fixture.data().account_role(1,'translator')
        self.assertEqual(self.client.post(BASE+'restart',json=command).status_code,403)
        self.assertEqual(len(self.scheduled),1)

    def test_schema_and_live_readiness(self):
        import json
        import time
        from jsonschema import Draft202012Validator
        spec=json.loads((fixture.ROOT/'schemas/process-operations.openapi.json').read_text(encoding='utf-8'))
        self.enable()
        self.runtime.start()
        deadline=time.monotonic()+5
        while self.runtime.supervisor_success is None and time.monotonic()<deadline:time.sleep(.02)
        result=self.client.get(BASE+'process')
        self.assertTrue(result.json['ready'])
        for name,response in [('Process',result),('Accepted',self.client.post(BASE+'restart',json=self.command())),
                              ('Failure',self.client.post(BASE+'restart',json={}))]:
            Draft202012Validator({'$ref':'#/components/schemas/'+name,'components':spec['components']}).validate(response.json)
        self.runtime.supervisor_success=time.monotonic()-30
        self.assertFalse(self.client.get(BASE+'process').json['ready'])


class LocalProcessOperationsTests(Scenarios,fixture.AppTestCase):
    profile='local'


class TeamProcessOperationsTests(Scenarios,fixture.AppTestCase):
    profile='team'


class ProcessControlTests(unittest.TestCase):
    def test_owner_waits_for_replacement_after_listener_closes(self):
        from threading import Event
        closed, release = Event(), Event()
        events = []
        def execute():
            if not release.wait(5):
                raise TimeoutError('test did not release replacement')
            events.append('exec')
        scheduler = SourceRestartScheduler(lambda: events.append('runtime'), closed.set,
            events.append, pause=lambda _: None, execute=execute)
        scheduler(lambda: events.append('failed'))
        try:
            self.assertTrue(closed.wait(5))
            with ThreadPoolExecutor(1) as pool:
                waiting = pool.submit(scheduler.wait)
                try:
                    self.assertFalse(waiting.done())
                    self.assertEqual(events, ['runtime'])
                finally:
                    release.set()
                waiting.result(timeout=5)
            self.assertEqual(events, ['runtime', 'exec'])
        finally:
            release.set()
            scheduler.wait()

    def test_concurrent_duplicate_schedules_one_replacement(self):
        scheduled=[];control=RuntimeProcessControl(lambda:True)
        control.install_scheduler(lambda failed:scheduled.append(failed))
        def restart(_):return control.restart(control.instance_id,'a'*32,1)
        with ThreadPoolExecutor(8) as executor:results=list(executor.map(restart,range(8)))
        self.assertEqual(len(scheduled),1)
        self.assertEqual(sum(not r['replayed'] for r in results),1)
        with self.assertRaises(ProjectError):control.restart(control.instance_id,'a'*32,2)

    def test_source_scheduler_orders_close_and_exec_without_real_side_effects(self):
        events=[];callbacks=[]
        scheduler=SourceRestartScheduler(lambda:events.append('runtime'),lambda:events.append('server'),lambda code:events.append(code),
                                        spawn=callbacks.append,pause=lambda seconds:events.append(seconds),execute=lambda:events.append('exec'))
        scheduler(lambda:events.append('failed'))
        self.assertEqual(events,[])
        callbacks[0]()
        self.assertEqual(events,[.8,'runtime','server','exec'])

    def test_source_failure_reports_without_retry_or_exception_contents(self):
        events=[]
        def fail():raise OSError('synthetic-private')
        scheduler=SourceRestartScheduler(lambda:events.append('runtime'),lambda:events.append('server'),events.append,
                                        spawn=lambda fn:fn(),pause=lambda _:None,execute=fail)
        scheduler(lambda:events.append('failed'))
        self.assertEqual(events,['runtime','server','failed','process_restart_failed'])
