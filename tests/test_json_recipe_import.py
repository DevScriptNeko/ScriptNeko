"""Structured JSON through real recipe commands, reviewed imports and export."""
import json
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.formats.contracts import FormatError
from scriptneko.services.edits import Actor


class JsonImportTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project = fixture.project_id()
        self.actor = Actor(user_id=1)
        self.source = self.runtime.paths.projects / 'Fixture/structured.json'

    def configure(self, mapping):
        current = self.runtime.recipes.get(1, 'fixture')
        recipe = current['template'] | dict(config=dict(mapping=mapping), sample_content=None)
        self.runtime.recipes.execute(1, dict(recipe=recipe, revision=current['revision'], operation_id=uuid4().hex))

    def import_data(self, data):
        original = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
        self.source.write_bytes(original)
        plan = self.runtime.transfers.preview(self.actor, self.project, {'source_key':'structured.json'}, 'fixture')
        self.assertEqual(self.runtime.editing.entries(self.project), [])
        choices = {row['key']:'import' for row in plan['changes']}
        result = self.runtime.transfers.apply(self.actor, self.project, plan['id'], choices)
        self.assertEqual(self.runtime.transfers.apply(self.actor, self.project, plan['id'], choices), result)
        self.assertEqual(self.source.read_bytes(), original)
        return plan

    def edit_and_export(self, plan):
        entries = self.runtime.editing.entries(self.project)
        for index, entry in enumerate(entries):
            self.runtime.edits.update_entry(self.actor, self.project, entry['document_id'], entry['id'],
                dict(changes={'target_text':'Przekład '+str(index)}, expected_revision=entry['revision'], operation_id=uuid4().hex))
        artifact = self.runtime.edit_exporter.artifact(self.project, plan['document_id'])
        return json.loads(artifact['bytes']), entries

    def test_nested_character_catalog_gender_and_translated_export_preserve_game_data(self):
        self.configure(dict(records=['scenes',{'each':True},'lines',{'each':True}],
            id=dict(mode='field', value={'pointer':'/id'}), sources=[{'pointer':'/locale/en'}], targets=['/locale/pl'],
            characters=dict(records=['cast',{'each':True}],id={'mode':'key'},link={'pointer':'/speaker_id'},
                            name={'pointer':'/name'},gender={'pointer':'/sex'})))
        data=dict(cast={'a':dict(name='Alice',sex='female'), 'b':dict(name='Bob',sex='male')},
                  scenes=[dict(keep={'build':[1,2]},lines=[dict(id='one',speaker_id='a',locale={'en':'Hello','pl':None,'ja':'こんにちは'}),
                                                          dict(id='two',speaker_id='b',locale={'en':'Goodbye','pl':''})])],
                  metadata={'scene_order':['intro'],'engine':'fixture'})
        plan = self.import_data(data)
        self.assertEqual([(u['speaker'],u['gender']) for u in plan['units']], [('Alice','F'),('Bob','M')])
        with self.runtime.edit_work() as work:
            stored = json.loads(work.connection.execute('SELECT snapshot FROM document_baselines WHERE document_id=?', (plan['document_id'],)).fetchone()[0])
            self.assertEqual(stored['units'], plan['units'])
        translator_input = self.runtime.templates.get_template('fixture').extract_texts(self.source)
        self.assertEqual([(u[1],u[3]) for u in translator_input], [('F','Alice'),('M','Bob')])
        output, entries = self.edit_and_export(plan)
        self.assertEqual([(e['unit_id'],e['speaker'],e['source_text']) for e in entries], [('one','Alice','Hello'),('two','Bob','Goodbye')])
        self.assertEqual([u['locale']['pl'] for u in output['scenes'][0]['lines']], ['Przekład 0','Przekład 1'])
        for row in output['scenes'][0]['lines']:
            row['locale']['pl'] = data['scenes'][0]['lines'][0 if row['id']=='one' else 1]['locale']['pl']
        self.assertEqual(output,data)

    def test_heterogeneous_records_keep_physical_ids_and_update_only_selected_text(self):
        self.configure(dict(records=['lines',{'each':True}],id={'mode':'path'},
            sources=[{'pointer':'/text'},{'pointer':'/2'},{'pointer':''}],targets=['/translation','/3','']))
        data={'lines':['Hello', {'text':'Goodbye','translation':None,'keep':True}, [7,'Alice','Welcome','']], 'keep':{'engine_version':3}}
        plan=self.import_data(data)
        self.assertEqual([u['key'] for u in plan['units']], ['json:/lines/0','json:/lines/1','json:/lines/2'])
        output, entries=self.edit_and_export(plan)
        self.assertEqual(output,{'lines':['Przekład 0',{'text':'Goodbye','translation':'Przekład 1','keep':True},[7,'Alice','Welcome','Przekład 2']], 'keep':{'engine_version':3}})
        self.assertEqual(len(entries),3)

    def test_bad_dialogue_value_fails_before_any_partial_entry_import(self):
        self.configure(dict(records=['lines',{'each':True}],id={'mode':'path'},sources=[{'pointer':'/text'}]))
        original=b'{"lines":[{"text":"First"},{"text":{"unexpected":"object"}}],"keep":true}'
        self.source.write_bytes(original)
        with self.assertRaises(FormatError):
            self.runtime.transfers.preview(self.actor,self.project,{'source_key':'structured.json'},'fixture')
        self.assertEqual(self.runtime.editing.entries(self.project),[])
        self.assertEqual(self.source.read_bytes(),original)


if __name__ == '__main__':
    import unittest
    unittest.main()
