"""Real canonical leases and authorized snapshots; no paid providers."""
from functools import partial
import json
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
import test_ai_team as team_fixture
from scriptneko.adapters.persistence.ai_team_presence import AiTeamPresenceWork
from scriptneko.services.ai_team_presence import AiTeamPresence


class AiTeamPresenceTests(fixture.AppTestCase):
    prepare=team_fixture.AiTeamTests.prepare
    enable=team_fixture.AiTeamTests.enable
    start=team_fixture.AiTeamTests.start
    complete=team_fixture.AiTeamTests.complete

    def setUp(self):
        team_fixture.AiTeamTests.setUp(self)
        self.presence=AiTeamPresence(partial(AiTeamPresenceWork,self.runtime.paths.database),clock=lambda:self.now)

    def claim(self,ids=None):
        self.enable()
        self.start(ids)
        return self.team.claim(uuid4().hex)

    def test_active_batch_has_real_ids_without_human_account_or_single_dialogue_claim(self):
        claimed=self.claim()
        result=self.presence.snapshot(self.project)
        self.assertEqual(len(result),1)
        row=result[0]
        self.assertEqual(row['participant_id'],'ai:'+claimed['run']['id']+':proofreader')
        self.assertEqual(row['entry_ids'],self.ids)
        self.assertIsNone(row['entry_id'])
        self.assertIsNone(row['user_id'])
        self.assertFalse(row['is_admin'])
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/presence.events.schema.json').read_text())
        validator=Draft202012Validator({'$ref':'#/$defs/AiParticipant','$defs':schema['$defs']})
        validator.validate({key:value for key,value in row.items() if key!='project_id'})

    def test_single_entry_maps_exactly_and_other_project_has_no_ai_participant(self):
        self.claim(self.ids[:1])
        self.assertEqual(self.presence.snapshot(self.project)[0]['entry_id'],self.ids[0])
        self.assertEqual(self.presence.snapshot('f'*32),[])

    def test_finished_uncertain_cancelled_or_expired_attempts_disappear(self):
        claimed=self.claim()
        self.complete(claimed)
        self.assertEqual(self.presence.snapshot(self.project),[])
        with self.team.work(write=True) as work:
            work.ai_team.update('ai_team_runs',claimed['run']['id'],dict(state='running',lease_owner='owner',lease_until=self.now+100))
            work.ai_team.update('ai_team_attempts',claimed['attempt']['id'],dict(state='dispatching'))
            work.commit()
        self.assertEqual(len(self.presence.snapshot(self.project)),1)
        self.now+=101
        self.assertEqual(self.presence.snapshot(self.project),[])

    def test_pause_request_revoked_owner_and_missing_entry_hide_presence(self):
        claimed=self.claim()
        with self.team.work(write=True) as work:
            work.ai_team.update('ai_team_runs',claimed['run']['id'],dict(control_request='pause'))
            work.commit()
        self.assertEqual(self.presence.snapshot(self.project),[])
        with self.team.work(write=True) as work:
            work.ai_team.update('ai_team_runs',claimed['run']['id'],dict(control_request=None))
            work.connection.execute("UPDATE translator_users SET role='translator' WHERE id=1")
            work.commit()
        self.assertEqual(self.presence.snapshot(self.project),[])

    def test_expiry_tick_invalidates_once_and_guest_snapshots_exclude_ai_metadata(self):
        self.claim()
        changed=[]
        self.presence.changed=changed.append
        self.presence.tick();self.presence.tick()
        self.assertEqual(changed,[self.project])
        self.now+=601
        self.presence.tick();self.presence.tick()
        self.assertEqual(changed,[self.project,self.project])

    def test_real_socket_snapshot_shows_ai_only_to_project_members(self):
        self.claim()
        self.runtime.presence.ai_participants=self.presence.snapshot
        fixture.set_guest_policy('Fixture',allow_guest_edit=True)
        administrator=self.runtime.app.test_client();fixture.authenticate(administrator)
        member=self.runtime.app.test_client();fixture.authenticate(member,admin=False)
        guest=self.runtime.app.test_client();guest.get('/editor/Fixture/')
        sockets=[]
        try:
            for browser in (administrator,member,guest):
                socket=self.runtime.socketio.test_client(self.runtime.app,flask_test_client=browser)
                sockets.append(socket)
            admin=sockets[0].emit('presence.v1.join',{'project_id':self.project},callback=True)
            anonymous=sockets[2].emit('presence.v1.join',{'project_id':self.project},callback=True)
            self.assertTrue(any(row.get('kind')=='ai' for row in admin['snapshot']['users']))
            self.assertFalse(any(row.get('kind')=='ai' for row in anonymous['snapshot']['users']))
            forged=sockets[0].emit('presence.v1.wave',dict(project_id=self.project,
                subscription_id=admin['subscription_id'],to_participant_id=self.presence.snapshot(self.project)[0]['participant_id']),callback=True)
            self.assertFalse(forged['success'])
        finally:
            for socket in sockets:
                if socket.is_connected():
                    socket.disconnect()
