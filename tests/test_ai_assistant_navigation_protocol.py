"""Typed navigation has no URL/write authority and needs host evidence."""
import json
import sqlite3
import unittest

from scriptneko.adapters.persistence.ai_assistant_schema import assistant_navigation
from scriptneko.domain.ai_assistant import decode
from scriptneko.services.edits import EditError


DID, GID = 'a' * 32, 'b' * 32
FACTS = dict(selected_dialogue=dict(dialogues=[dict(id=7, document_id=DID)]),
             graphic_details=dict(graphic=dict(id=GID)), task_details=dict(task=dict(id=9)))


class AssistantNavigationProtocolTests(unittest.TestCase):
    def decode(self, navigation, **changes):
        return decode(json.dumps(dict(type='answer', text='Opening the requested project view.', navigation=navigation)),
                      facts=FACTS, navigation_modules=['dialogues', 'tasks', 'graphics', 'statistics'], **changes)

    def test_each_kind_preserves_exact_typed_target(self):
        for target in (dict(kind='dialogue', document_id=DID, entry_id=7), dict(kind='document', document_id=DID),
                       dict(kind='graphic', graphic_id=GID), dict(kind='task', task_id=9),
                       dict(kind='module', module='statistics')):
            with self.subTest(target=target):
                for final in (False, True):
                    self.assertEqual(self.decode(target, final=final)['navigation'], target)

    def test_legacy_answers_and_explicit_null_remain_compatible(self):
        value = dict(type='answer', text='A normal reply.')
        self.assertEqual(decode(json.dumps(value)), value | dict(proposals=[], tag_suggestions=[]))
        self.assertIsNone(self.decode(None)['navigation'])

    def test_list_documents_evidence_supports_empty_files_without_dialogue_rows(self):
        target = dict(kind='document', document_id='c' * 32)
        facts = dict(list_documents=dict(documents=[dict(id='c' * 32, file_key='empty.json', dialogue_count=0)]))
        answer = dict(type='answer', text='Opening the requested file.', navigation=target)
        self.assertEqual(decode(json.dumps(answer), facts=facts, navigation_modules=['dialogues'])['navigation'], target)

    def test_unknown_fields_urls_paths_writes_and_extra_targets_are_rejected(self):
        valid = dict(kind='dialogue', document_id=DID, entry_id=7)
        bad = [False, [], '', [valid], {}, valid | dict(url='https://example.org'),
               valid | dict(file_key='../other.json'), valid | dict(project_id='c' * 32),
               valid | dict(javascript='alert(1)'), dict(kind='delete', entry_id=7),
               dict(kind=['dialogue'], document_id=DID, entry_id=7),
               dict(kind='module', module='settings'), dict(kind='module', module='translation')]
        for target in bad:
            with self.subTest(target=target), self.assertRaises(EditError) as error:
                self.decode(target)
            self.assertEqual(error.exception.code, 'response_invalid')

    def test_unknown_or_wrongly_typed_identities_never_gain_navigation(self):
        bad = [dict(kind='dialogue', document_id=DID, entry_id=True),
               dict(kind='dialogue', document_id=DID, entry_id=8),
               dict(kind='dialogue', document_id='c' * 32, entry_id=7),
               dict(kind='document', document_id='../file'), dict(kind='document', document_id='c' * 32),
               dict(kind='task', task_id=True), dict(kind='task', task_id='9'),
               dict(kind='task', task_id=1 << 63), dict(kind='graphic', graphic_id='c' * 32)]
        for target in bad:
            with self.subTest(target=target), self.assertRaises(EditError) as error:
                self.decode(target)
            self.assertEqual(error.exception.code, 'response_invalid')

    def test_navigation_does_not_relax_json_or_mutation_protocol(self):
        raw = json.dumps(dict(type='answer', text='Open.', navigation=dict(kind='module', module='statistics')))
        for invalid in ('```json\n' + raw + '\n```', raw + raw,
                        '{"type":"answer","text":"Open.","navigation":null,"navigation":null}',
                        json.dumps(dict(type='tools', requests=[dict(name='project_summary')], navigation=None))):
            with self.subTest(invalid=invalid), self.assertRaises(EditError):
                decode(invalid, navigation_modules=['statistics'])
        with self.assertRaises(EditError):
            decode(json.dumps(dict(type='answer', text='Open.', navigation=dict(kind='module', module='statistics'),
                                   proposals=[dict(entry_id=7, expected_revision=0, target_text='Changed', rationale='')])),
                   facts=FACTS, navigation_modules=['statistics'])

    def test_migration_keeps_old_answer_and_adds_no_historical_navigation(self):
        connection = sqlite3.connect(':memory:')
        self.addCleanup(connection.close)
        connection.execute('CREATE TABLE ai_assistant_turns(id TEXT PRIMARY KEY,answer TEXT)')
        connection.execute("INSERT INTO ai_assistant_turns VALUES ('old','Historical answer')")
        assistant_navigation(connection, None)
        self.assertEqual(connection.execute('SELECT id,answer,navigation FROM ai_assistant_turns').fetchone(),
                         ('old', 'Historical answer', None))


if __name__ == '__main__':
    unittest.main()
