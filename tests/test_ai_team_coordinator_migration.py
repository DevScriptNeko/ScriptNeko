"""V56→V57 preserves paid history, frozen stages and command replay authority."""
from copy import deepcopy
from functools import partial
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scriptneko.adapters.persistence.ai_team import AiTeamRepository, AiTeamWork
from scriptneko.adapters.persistence.ai_team_coordinator_schema import ROLE_TABLES
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.domain.ai_team import defaults, digest
from scriptneko.services.ai_team import AiTeam
from scriptneko.services.edits import EditError


class CoordinatorMigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'migration.sqlite'
        migrate(self.database, migrations=MIGRATIONS[:56])
        self.pid = 'a' * 32
        self.saved = defaults('full_localization')
        self.saved['enabled'] = True
        self.saved['roles'].pop('coordinator')
        self.saved['roles']['proofreader']['prompts']['dialogues'] = 'Keep this custom review instruction.'
        self.before = {}
        self.commands = []
        with connect(self.database) as conn:
            conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,'Fixture','fixture',?)",
                (self.pid, json.dumps(dict(folder='Fixture', source_locale='en', target_locale='pl', _ai_team=self.saved))))
            conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'Admin','fixture','admin')")
            conn.execute("INSERT INTO package_people VALUES ('historical-person',?,'Original account','user:1',1)", (self.pid,))
            for index, (state, attempt_state) in enumerate((('running', 'received'), ('awaiting_review', 'completed'), ('uncertain', 'uncertain')), 1):
                rid, did = str(index) * 32, str(index + 4) * 32
                conn.execute('INSERT INTO documents(id,project_id,file_key) VALUES (?,?,?)', (did, self.pid, str(index) + '.json'))
                conn.execute('INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text,target_text,revision) VALUES (?,?,?,\'Hello\',\'Cześć\',4)', (index, did, 'u' + str(index)))
                plan = dict(roles={role:dict(provider='fixture', model='saved-model', version='1', implementation_hash='e' * 64, settings={'api_key':'private-fixture'}) for role in self.saved['roles']}, timeout=60,
                    technical_prompt='Exact frozen technical prompt', default_project_prompt='Exact frozen game prompt',
                    role_prompts={role:self.saved['roles'][role]['prompts']['dialogues'] for role in self.saved['roles']})
                snapshot = dict(entries=[dict(id=index, document_id=did, unit_id='u' + str(index), source_text='Hello', target_text='Cześć', speaker='', revision=4)],
                    context=dict(id=self.pid, source_locale='en', target_locale='pl'), provider_plan=plan,
                    role_order=['translator', 'proofreader', 'lore'], settings_revision=digest(self.saved))
                conn.execute('''INSERT INTO ai_team_runs(id,project_id,kind,document_id,actor_id,state,revision,snapshot,settings,source,next_role,calls_used,tokens_used,tokens_reserved,usage_known,lease_owner,lease_until,created_at,updated_at)
                    VALUES (?,?,'dialogues',?,1,?,3,?,?,?,1,2,87,31,0,'existing-lease',9999999999,10,20)''',
                    (rid, self.pid, did, state, json.dumps(snapshot), json.dumps(self.saved), json.dumps(dict(channel='internal'))))
                proposal_id = str(index + 1) * 32
                conn.execute('''INSERT INTO ai_team_proposals(id,run_id,project_id,document_id,entry_id,base_revision,source_text,target_before,proposed_text,rationale,role,diagnostics,state,created_at,updated_at)
                    VALUES (?,?,?,?,?,4,'Hello','Cześć','Witaj','Review','proofreader','[]','pending',10,20)''',
                    (proposal_id, rid, self.pid, did, index))
                results = json.dumps([dict(entry_id=index, target_text='Witaj', rationale='Review', issues=[], verdict='revise')]) if attempt_state == 'completed' else None
                conn.execute('''INSERT INTO ai_team_attempts(id,run_id,role,round,number,state,request,response,results,usage_tokens,token_reservation,started_at,finished_at)
                    VALUES (?,?,'proofreader',1,1,?,?,?,?,87,31,10,20)''',
                    (str(index + 4) * 32, rid, attempt_state, '{ "system": "Exact paid request", "user": "1::Hello" }', 'Exact paid response\n 日本語', results))
                conn.execute("INSERT INTO package_attributions(table_name,row_id,field_name,person_id) VALUES ('ai_team_runs',?,'actor_id','historical-person')", (rid,))
                row = AiTeamRepository(conn).run(self.pid, rid)
                self.before[rid] = (snapshot, deepcopy(row))
                historical_response = AiTeam.public_run(row)
                historical_response['entry_count'] = historical_response.pop('item_count')
                for field in ('kind', 'graphic_ids', 'tokens_reserved'):
                    historical_response.pop(field)
                for role_settings in historical_response['settings']['roles'].values():
                    role_settings.pop('prompts')
                for action, target, body in (
                    ('start', None, dict(kind='dialogues',document_id=did,entry_ids=[index],config_revision=digest(self.saved),operation_id='start-replay-' + str(index) * 16,confirm_cost=True)),
                    ('control', rid, dict(action='pause',expected_revision=3,operation_id='control-replay-' + str(index) * 16,confirm_retry=False))):
                    conn.execute('INSERT INTO ai_team_operations VALUES (?,?,?,?)', ('user:1', body['operation_id'], digest([action,self.pid,target,body,None]), json.dumps(dict(success=True,run=historical_response))))
                    self.commands.append((action, rid, body))
            conn.commit()

    def test_existing_runs_paid_bytes_foreign_rows_and_receipts_survive_exactly(self):
        with connect(self.database) as conn:
            exchanges = [tuple(row) for row in conn.execute('SELECT * FROM ai_team_attempts ORDER BY id')]
            commands = [tuple(row)[:3] for row in conn.execute('SELECT * FROM ai_team_operations ORDER BY operation_id')]
        self.assertEqual(migrate(self.database, migrations=MIGRATIONS[:57]), 1)
        with connect(self.database) as conn:
            self.assertEqual([tuple(row) for row in conn.execute('SELECT * FROM ai_team_attempts ORDER BY id')], exchanges)
            self.assertEqual([tuple(row)[:3] for row in conn.execute('SELECT * FROM ai_team_operations ORDER BY operation_id')], commands)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM package_attributions').fetchone()[0], 3)
            metadata = json.loads(conn.execute('SELECT metadata FROM projects').fetchone()[0])
            self.assertEqual(metadata['_ai_team']['roles']['coordinator'], defaults()['roles']['coordinator'])
            for rid, (snapshot, original) in self.before.items():
                row = AiTeamRepository(conn).run(self.pid, rid)
                self.assertEqual(row['snapshot'], snapshot | {'settings_revision':digest(row['settings'])})
                self.assertEqual(row['settings']['roles']['proofreader'], self.saved['roles']['proofreader'])
                self.assertFalse(row['settings']['roles']['coordinator']['enabled'])
                for field in set(original) - {'settings', 'snapshot'}:
                    self.assertEqual(row[field], original[field], field)
            for table in ROLE_TABLES:
                definition = conn.execute('SELECT sql FROM sqlite_master WHERE name=?', (table,)).fetchone()[0]
                self.assertIn("'coordinator'", definition)
        self.assertEqual(migrate(self.database, migrations=MIGRATIONS[:57]), 0)

    def test_historical_start_control_replay_never_calls_provider_or_adds_stage(self):
        # Current services run only after startup has adopted the full schema.
        # Historical receipts must remain replayable through that real path.
        migrate(self.database)
        def forbidden(*_):
            self.fail('Replay must not create a paid plan')
        team = AiTeam(partial(AiTeamWork,self.database), None, forbidden, None, None)
        for action, rid, body in self.commands:
            result = team.start(1,self.pid,body) if action == 'start' else team.control(1,self.pid,rid,body)
            self.assertIn('coordinator', result['run']['settings']['roles'])
            self.assertFalse(result['run']['settings']['roles']['coordinator']['enabled'])
            self.assertEqual(result['run']['kind'], 'dialogues')
            self.assertEqual(result['run']['item_count'], 1)
            self.assertEqual(result['run']['graphic_ids'], [])
            self.assertEqual(result['run']['tokens_reserved'], 0)
            self.assertNotIn('entry_count', result['run'])
        with connect(self.database) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_team_attempts').fetchone()[0], 3)
            self.assertEqual(conn.execute('SELECT SUM(calls_used) FROM ai_team_runs').fetchone()[0], 6)
        with self.assertRaises(EditError) as error:
            team.configure(1,self.pid,dict(revision=digest(self.saved),operation_id='old-config-command',settings=self.saved))
        self.assertEqual(error.exception.code, 'invalid')

    def test_new_role_database_constraint_is_closed(self):
        migrate(self.database, migrations=MIGRATIONS[:57])
        with connect(self.database) as conn:
            conn.execute("UPDATE ai_team_proposals SET role='coordinator'")
            conn.execute("UPDATE ai_team_attempts SET role='coordinator'")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE ai_team_attempts SET role='unregistered-role'")
            conn.commit()

    def test_pre_v56_receipt_configuration_prompts_gain_canonical_response_shape(self):
        historic = deepcopy(self.saved)
        for row in historic['roles'].values():
            row.pop('prompts')
        result = dict(success=True, project_id=self.pid, settings=historic,
            revision=digest(historic), presets=[dict(id='full_localization', settings=historic)],
            can_configure=True, can_start=True)
        with connect(self.database) as conn:
            conn.execute('INSERT INTO ai_team_operations VALUES (?,?,?,?)',
                ('user:1', 'older-config-receipt', 'e' * 64, json.dumps(result)))
            conn.commit()
        migrate(self.database, migrations=MIGRATIONS[:57])
        with connect(self.database) as conn:
            receipt = AiTeamRepository(conn).receipt('user:1', 'older-config-receipt')
        self.assertEqual(receipt['fingerprint'], 'e' * 64)
        value = receipt['result']
        self.assertEqual(value['revision'], digest(value['settings']))
        self.assertEqual(value['settings']['roles']['coordinator'], defaults()['roles']['coordinator'])
        self.assertIn('prompts', value['presets'][0]['settings']['roles']['translator'])
        self.assertFalse(value['graphics_available'])


if __name__ == '__main__':
    unittest.main()
