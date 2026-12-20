"""Portable AI-team graphs use disposable fixtures; no models or live projects."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
import zipfile

import test_project_packages as fixtures
from scriptneko.adapters.persistence.package_people import export_person
from scriptneko.domain.ai_team import defaults, digest
from scriptneko.project_packages import PackageError
from scriptneko.project_packages.archive import json_bytes
from scriptneko.project_packages.ai_team import TABLES


class AiTeamTransferTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.ProjectPackagesTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.task_id, _ = self.f.seed_complete()
        self.settings = defaults()
        self.settings['enabled'] = True
        self.f.metadata['_ai_team'] = self.settings
        self.f.conn.execute('UPDATE projects SET metadata=? WHERE id=?',
                            (json.dumps(self.f.metadata), self.f.project))
        self.run_id, self.proposal_id, self.attempt_id = 'a' * 32, 'b' * 32, 'c' * 32
        self.snapshot = dict(
            entries=[dict(id=10, document_id='doc', unit_id='u10', source_text='日本語',
                          target_text='', speaker='alice', revision=7)],
            context=dict(id=self.f.project, engine='fixture', source_locale='ja', target_locale='pl',
                prompt_mode='default', prompt='', story_context='Story old row 10',
                characters=[deepcopy(fixtures.CHARACTER)], glossary=[dict(term='名前', trans='Name')],
                context_version=0, glossary_revision='d' * 64),
            provider_plan=dict(roles=dict(proofreader=dict(provider='fixture', model='fixture-model',
                version='1.0.0', implementation_hash='e' * 64,
                settings=dict(api_key='private-provider-key', temperature=.2))),
                timeout=60, technical_prompt='Technical', default_project_prompt='Game instructions',
                role_prompts={'proofreader':self.settings['roles']['proofreader']['prompts']['dialogues']}),
            role_order=['proofreader'], settings_revision=digest(self.settings))
        self.f.conn.execute('''INSERT INTO ai_team_runs
            (id,project_id,kind,document_id,actor_id,state,revision,snapshot,settings,source,
             next_role,calls_used,tokens_used,usage_known,lease_owner,lease_until,control_request,created_at,updated_at)
            VALUES (?,?,'dialogues','doc',1,'running',3,?,?,?,0,1,25,1,'private-lease-owner',9999999999,'pause',100,101)''',
            (self.run_id, self.f.project, json.dumps(self.snapshot), json.dumps(self.settings),
             json.dumps(dict(channel='mcp', client_name='Synthetic ChatGPT'))))
        self.f.conn.execute('''INSERT INTO ai_team_proposals
            (id,run_id,project_id,document_id,entry_id,base_revision,source_text,target_before,
             proposed_text,rationale,role,diagnostics,state,revision,accepted_by,accepted_operation_id,created_at,updated_at)
            VALUES (?,?,?,'doc',10,7,'日本語','','Proposed text','Do not rewrite row 10','proofreader',?,'pending',2,2,'private-accept-command',100,101)''',
            (self.proposal_id,self.run_id,self.f.project,json.dumps([
                dict(code='format_tokens_changed',severity='warning'),
                dict(code='model_review',severity='warning',message='Check style')])))
        results = [dict(entry_id=10,target_text='Proposed text',rationale='Do not rewrite row 10',issues=[],verdict='revise')]
        request = dict(system='Exact historical request', user='10::日本語')
        self.f.conn.execute('''INSERT INTO ai_team_attempts
            (id,run_id,role,round,number,state,request,response,results,usage_tokens,started_at,finished_at)
            VALUES (?,?,'proofreader',1,1,'completed',?,'10::Proposed text',?,25,100,101)''',
            (self.attempt_id,self.run_id,json.dumps(request),json.dumps(results)))
        self.f.conn.execute('INSERT INTO ai_team_task_origins VALUES (?,?,?,?,?,?)',
            (self.task_id,self.run_id,self.proposal_id,'proofreader','fixture','fixture-model'))
        self.f.conn.execute('INSERT INTO ai_team_operations VALUES (?,?,?,?)',
            ('user:1','private-receipt-command','f' * 64,'{}'))
        self.f.conn.execute('''INSERT INTO ai_team_task_intents
            VALUES (?,?,?,1,'private-task-command','{}',NULL,100)''',
            ('f' * 32,self.proposal_id,self.f.project))
        self.f.conn.commit()

    def package(self):
        return self.f.export()

    def target(self, package):
        conn = self.f.destination()
        result = self.f.engine.apply(conn,package,project_id='9' * 32,folder='TeamClone',
            actor_map={'user:1':99,'user:2':99})
        return conn,result

    def rewrite_section(self, package, name, mutate):
        path = 'data/' + name + '.jsonl'
        def change(values):
            rows = [json.loads(line) for line in values[path].splitlines()]
            mutate(rows)
            self.f.change_data(values,path,b''.join(json_bytes(row) for row in rows))
        return self.f.rewrite(package,change)

    def test_complete_graph_remaps_typed_references_and_keeps_request_text_exact(self):
        package = self.package()
        conn, imported = self.target(package)
        maps = imported.id_maps
        run = conn.execute('SELECT * FROM ai_team_runs').fetchone()
        proposal = conn.execute('SELECT * FROM ai_team_proposals').fetchone()
        attempt = conn.execute('SELECT * FROM ai_team_attempts').fetchone()
        origin = conn.execute('SELECT * FROM ai_team_task_origins').fetchone()
        self.assertEqual(run['id'],maps['ai_team_runs'][self.run_id])
        self.assertEqual(proposal['run_id'],run['id'])
        self.assertEqual(attempt['run_id'],run['id'])
        self.assertEqual(origin['run_id'],run['id'])
        self.assertEqual(origin['proposal_id'],proposal['id'])
        self.assertEqual(origin['task_id'],maps['translator_tasks'][self.task_id])
        snapshot = json.loads(run['snapshot'])
        self.assertEqual(snapshot['context']['id'],'9' * 32)
        self.assertEqual(snapshot['entries'][0]['id'],maps['translator_editor_entries'][10])
        self.assertEqual(snapshot['entries'][0]['document_id'],maps['documents']['doc'])
        self.assertEqual(snapshot['context']['characters'][0]['id'],maps['characters'][fixtures.CHARACTER['id']])
        self.assertEqual(json.loads(attempt['results'])[0]['entry_id'],maps['translator_editor_entries'][10])
        self.assertEqual(json.loads(attempt['request'])['user'],'10::日本語')
        self.assertEqual(attempt['response'],'10::Proposed text')
        self.assertEqual(proposal['rationale'],'Do not rewrite row 10')
        self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')),[])

    def test_import_is_inert_and_does_not_apply_pending_translation(self):
        package = self.package()
        conn, _ = self.target(package)
        run = conn.execute('SELECT * FROM ai_team_runs').fetchone()
        self.assertEqual(run['state'],'imported')
        self.assertIsNone(run['lease_owner'])
        self.assertIsNone(run['lease_until'])
        self.assertIsNone(run['control_request'])
        self.assertFalse(json.loads(run['settings'])['enabled'])
        metadata = json.loads(conn.execute('SELECT metadata FROM projects').fetchone()[0])
        self.assertFalse(metadata['_ai_team']['enabled'])
        proposal = conn.execute('SELECT * FROM ai_team_proposals').fetchone()
        self.assertEqual(proposal['state'],'superseded')
        self.assertIsNone(proposal['accepted_operation_id'])
        self.assertIsNone(conn.execute('SELECT target_text FROM translator_editor_entries WHERE id=?',
                                      (proposal['entry_id'],)).fetchone()[0])
        for table in ('ai_team_operations','ai_team_task_intents','translation_jobs','edit_operations'):
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0],0)

    def test_account_mapping_retains_original_people_even_many_to_one(self):
        package = self.package()
        conn,_ = self.target(package)
        run = conn.execute('SELECT id,actor_id FROM ai_team_runs').fetchone()
        proposal = conn.execute('SELECT id,accepted_by FROM ai_team_proposals').fetchone()
        self.assertEqual(run['actor_id'],99)
        self.assertEqual(proposal['accepted_by'],99)
        self.assertEqual(export_person(conn,'ai_team_runs',run['id'],'actor_id')['label'],'Synthetic Alice')
        self.assertEqual(export_person(conn,'ai_team_proposals',proposal['id'],'accepted_by')['label'],'Synthetic Bob')

    def test_archive_excludes_provider_settings_leases_intents_and_receipts(self):
        package = self.package()
        with zipfile.ZipFile(package.path) as archive:
            raw = b'\n'.join(archive.read(name) for name in archive.namelist() if name.startswith('data/'))
        for private in (b'private-provider-key',b'private-lease-owner',b'private-accept-command',
                        b'private-receipt-command',b'private-task-command'):
            self.assertNotIn(private,raw)
        self.assertNotIn('settings',package.sections['ai_team_runs'][0]['snapshot']['provider_plan']['roles']['proofreader'])

    def test_model_review_diagnostic_message_survives_exactly(self):
        package = self.package()
        conn,_ = self.target(package)
        diagnostics = json.loads(conn.execute('SELECT diagnostics FROM ai_team_proposals').fetchone()[0])
        self.assertEqual(diagnostics[1],dict(code='model_review',severity='warning',message='Check style'))
        for value in ('wrong-severity', ['forged-string-diagnostic']):
            def mutation(rows):
                if isinstance(value, str):
                    rows[0]['diagnostics'][0]['severity'] = value
                else:
                    rows[0]['diagnostics'] = value
            with self.subTest(value=value), self.assertRaises(PackageError):
                self.f.engine.preview(self.rewrite_section(package,'ai_team_proposals',mutation))

    def test_reexport_preserves_all_team_content_and_participant_provenance(self):
        package = self.package()
        conn, imported = self.target(package)
        staged = self.f.engine.stage(package,self.f.root / 'team-stage',imported.id_maps)
        conn.commit()
        conn.execute('BEGIN')
        exported = self.f.engine.export(conn,'9' * 32,self.f.root / 'team-second.zip',
            project_root=staged.project,recipes={'fixture':fixtures.RECIPE},include_chat=False)
        conn.rollback()
        again = self.f.engine.preview(exported.path)
        for name in TABLES:
            self.assertEqual(len(again.sections[name]),len(package.sections[name]))
        self.assertEqual(again.sections['ai_team_attempts'][0]['response'],'10::Proposed text')
        self.assertEqual(again.sections['ai_team_runs'][0]['state'],'imported')
        self.assertEqual(len(again.participants),2)

    def test_schema_49_archive_without_feature_sections_has_explicit_empty_adaptation(self):
        package = self.package()
        def older(values):
            manifest = json.loads(values['manifest.json'])
            manifest['source']['schema_version'] = 49
            from scriptneko.project_packages.schema import SECTIONS
            for name in [section.table for section in SECTIONS if section.introduced_version>49]:
                path = manifest['sections'].pop(name)['path']
                manifest['files'].pop(path)
                manifest['counts'].pop(name)
                values.pop(path)
            metadata = json.loads(values['data/project.json'])
            metadata.pop('_ai_team')
            raw = json_bytes(metadata)
            values['data/project.json'] = raw
            manifest['files']['data/project.json'].update(size=len(raw),sha256=sha256(raw).hexdigest())
            values['manifest.json'] = json_bytes(manifest)
        adapted = self.f.engine.preview(self.f.rewrite(package,older))
        self.assertTrue(all(adapted.sections[name] == [] for name in TABLES))
        conn,_ = self.target(adapted)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_team_runs').fetchone()[0],0)

    def test_schema_50_cannot_omit_a_team_section(self):
        package = self.package()
        def missing(values):
            manifest = json.loads(values['manifest.json'])
            name = 'ai_team_attempts'
            path = manifest['sections'].pop(name)['path']
            manifest['files'].pop(path)
            manifest['counts'].pop(name)
            values.pop(path)
            values['manifest.json'] = json_bytes(manifest)
        with self.assertRaises(PackageError):
            self.f.engine.preview(self.f.rewrite(package,missing))

    def test_forged_provider_secrets_or_authority_are_rejected(self):
        package = self.package()
        mutations = [lambda rows: rows[0]['snapshot']['provider_plan']['roles']['proofreader'].update(settings={'api_key':'forged'}),
                     lambda rows: rows[0].update(lease_owner='forged'),
                     lambda rows: rows[0]['source'].update(grant_id='forged'),
                     lambda rows: rows[0]['source'].update(client_id='https://secret.example/client.json')]
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(PackageError):
                self.f.engine.preview(self.rewrite_section(package,'ai_team_runs',mutation))

    def test_cross_document_proposals_and_unknown_attempt_entry_ids_rejected(self):
        package = self.package()
        invalid = [ ('ai_team_proposals',lambda rows: rows[0].update(entry_id=11)),
                    ('ai_team_attempts',lambda rows: rows[0]['results'][0].update(entry_id=999999)),
                    ('ai_team_task_origins',lambda rows: rows[0].update(proposal_id='0' * 32)),
                    ('ai_team_runs',lambda rows: rows[0]['snapshot']['context'].update(id='other-project'))]
        for name, mutation in invalid:
            with self.subTest(name=name), self.assertRaises(PackageError):
                self.f.engine.preview(self.rewrite_section(package,name,mutation))

    def test_unknown_states_and_excessive_call_counts_rejected(self):
        package = self.package()
        for mutation in (lambda rows: rows[0].update(state='auto_apply'),
                         lambda rows: rows[0].update(calls_used=999)):
            with self.subTest(mutation=mutation), self.assertRaises(PackageError):
                self.f.engine.preview(self.rewrite_section(package,'ai_team_runs',mutation))

    def test_decided_history_stays_decided_and_cannot_be_replayed_as_a_write(self):
        self.f.conn.execute("UPDATE ai_team_proposals SET state='accepted' WHERE id=?",(self.proposal_id,))
        self.f.conn.execute("UPDATE ai_team_runs SET state='completed' WHERE id=?",(self.run_id,))
        self.f.conn.execute("UPDATE translator_editor_entries SET target_text='Proposed text',revision=8 WHERE id=10")
        self.f.conn.commit()
        conn,_ = self.target(self.package())
        self.assertEqual(conn.execute('SELECT state FROM ai_team_proposals').fetchone()[0],'accepted')
        self.assertIsNone(conn.execute('SELECT accepted_operation_id FROM ai_team_proposals').fetchone()[0])
        self.assertEqual(conn.execute('SELECT state FROM ai_team_runs').fetchone()[0],'imported')

    def test_imported_controls_are_denied_and_retirement_preserves_inaccessible_history(self):
        from functools import partial
        from scriptneko.adapters.persistence.ai_team import AiTeamWork
        from scriptneko.services.ai_team import AiTeam
        from scriptneko.services.edits import Actor, EditError
        from scriptneko.services.projects import ProjectsService
        package = self.package()
        conn, imported = self.target(package)
        database = conn.execute('PRAGMA database_list').fetchone()['file']
        conn.commit()
        work = partial(AiTeamWork,database)
        team = AiTeam(work,None,None,None,None)
        run_id = imported.id_maps['ai_team_runs'][self.run_id]
        proposal_id = imported.id_maps['ai_team_proposals'][self.proposal_id]
        self.assertEqual(team.read(99,'9' * 32,run_id)['run']['state'],'imported')
        with self.assertRaises(EditError):
            team.control(99,'9' * 32,run_id,dict(action='resume',expected_revision=3,
                operation_id='forbidden-resume-command',confirm_retry=True))
        self.assertFalse(hasattr(team,'decide'))
        self.assertIsNone(team.read(99,'9' * 32,run_id)['proposals'][0]['execution'])
        ProjectsService(work).retire(99,'9' * 32,delete_folder=False)
        with self.assertRaises(EditError):
            team.read(99,'9' * 32,run_id)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM ai_team_runs').fetchone()[0],1)
        self.assertIsNone(team.claim('no-paid-work-after-retire'))

    def test_detached_historical_entry_reference_gets_a_reserved_new_identity(self):
        snapshot = deepcopy(self.snapshot)
        snapshot['entries'].append(dict(id=13,document_id='doc',unit_id='gone',source_text='Old source',
                                        target_text='',speaker='',revision=2))
        results = [dict(entry_id=10,target_text='Proposed text',rationale='',issues=[],verdict='revise'),
                   dict(entry_id=13,target_text='Detached',rationale='',issues=[],verdict='revise')]
        self.f.conn.execute('UPDATE ai_team_runs SET snapshot=? WHERE id=?',(json.dumps(snapshot),self.run_id))
        self.f.conn.execute('UPDATE ai_team_attempts SET results=? WHERE id=?',(json.dumps(results),self.attempt_id))
        self.f.conn.commit()
        conn, imported = self.target(self.package())
        detached = imported.id_maps['translator_editor_entries'][13]
        self.assertIsNone(conn.execute('SELECT id FROM translator_editor_entries WHERE id=?',(detached,)).fetchone())
        actual = json.loads(conn.execute('SELECT snapshot FROM ai_team_runs').fetchone()[0])
        self.assertEqual(actual['entries'][1]['id'],detached)
        document = imported.id_maps['documents']['doc']
        inserted = conn.execute("INSERT INTO translator_editor_entries(document_id,unit_id,source_text) VALUES (?,'future','Future')",(document,)).lastrowid
        self.assertGreater(inserted,detached)


if __name__ == '__main__':
    unittest.main()
