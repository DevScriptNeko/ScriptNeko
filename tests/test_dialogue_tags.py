"""Disposable tags workflow: isolation, CAS, receipts and unchanged translations."""
from functools import partial
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.dialogue_tags import DialogueTagsWork
from scriptneko.services.dialogue_tags import DialogueTags
from scriptneko.services.edits import Actor, Edit, EditError


class DialogueTagsTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project, self.document = fixture.document('Fixture', 'tags.json')
        self.runtime.editing.import_units(Actor(1), self.project, self.document, [
            dict(unit_id='one', source_text='The Silver Key', target_text='Srebrny klucz'),
            dict(unit_id='two', source_text='Hello', target_text='Witaj')])
        with self.runtime.edit_work(write=True) as work:
            self.ids = [row[0] for row in work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=? ORDER BY id', (self.document,))]
            work.commit()
        self.events = []
        self.tags = DialogueTags(partial(DialogueTagsWork, self.runtime.paths.database),
                                 changed=lambda *args: self.events.append(args), clock=lambda: 10000.)

    def create(self, name='Item', uid=1):
        body = dict(name=name, color='#a78bfa', operation_id=uuid4().hex)
        return body, self.tags.create(uid, self.project, body)['tag']

    def assign(self, ids, revision=0, entry=None, **options):
        body = dict(tag_ids=ids, expected_revision=revision, operation_id=uuid4().hex)
        return body, self.tags.assign(1, self.project, self.document, entry or self.ids[0], body, **options)

    def test_catalog_names_normalized_unique_and_literal_search(self):
        self.create('  Ｉｔｅｍ  ')
        self.assertEqual(self.tags.catalog(1, self.project, q='ITEM')['tags'][0]['name'], 'Item')
        with self.assertRaises(EditError) as error:
            self.create('item')
        self.assertEqual(error.exception.code, 'conflict')
        self.create('%_quote\'')
        self.assertEqual(self.tags.catalog(1, self.project, q='%_')['total'], 1)
        self.assertEqual(self.tags.catalog(1, self.project, q="' OR 1=1 --")['total'], 0)

    def test_create_and_update_replay_and_cas(self):
        body, tag = self.create()
        self.assertEqual(self.tags.create(1, self.project, body)['tag'], tag)
        body = dict(name='Quest Item', color='#34d399', expected_revision=tag['revision'], operation_id=uuid4().hex)
        result = self.tags.update(1, self.project, tag['id'], body)
        self.assertEqual(result['tag']['revision'], 1)
        self.assertEqual(self.tags.update(1, self.project, tag['id'], body), result)
        with self.assertRaises(EditError):
            self.tags.update(1, self.project, tag['id'], dict(body, operation_id=uuid4().hex))

    def test_assignment_independent_revision_history_and_idempotency(self):
        _, tag = self.create()
        original = fixture.stored_entry(self.ids[0])
        with self.tags.work() as work:
            history_before = work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE entry_id=?', (self.ids[0],)).fetchone()[0]
        body, result = self.assign([tag['id']], source='mcp')
        self.assertEqual(result['revision'], 1)
        self.assertEqual(result['tags'][0]['source'], 'mcp')
        self.assertEqual(self.tags.assign(1, self.project, self.document, self.ids[0], body, source='mcp'), result)
        after = fixture.stored_entry(self.ids[0])
        for key in ('target_text', 'revision', 'entry_status', 'last_edited_by'):
            self.assertEqual(after[key], original[key])
        with self.tags.work() as work:
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM dialogue_tag_history').fetchone()[0], 1)
            self.assertEqual(work.connection.execute('SELECT COUNT(*) FROM translator_editor_history WHERE entry_id=?', (self.ids[0],)).fetchone()[0], history_before)
        self.assertEqual(self.tags.catalog(1, self.project)['tags'][0]['entry_count'], 1)

    def test_noop_receipt_does_not_advance_assignment_revision(self):
        _, tag = self.create()
        self.assign([tag['id']])
        _, result = self.assign([tag['id']], revision=1)
        self.assertEqual(result['revision'], 1)
        _, removed = self.assign([], revision=1)
        self.assertEqual(removed['revision'], 2)
        self.assertEqual(self.tags.catalog(1, self.project)['tags'][0]['entry_count'], 0)

    def test_stale_command_cannot_overwrite_new_assignments(self):
        _, tag = self.create()
        self.assign([tag['id']])
        with self.assertRaises(EditError) as error:
            self.assign([], revision=0)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(self.tags.read(1, self.project, self.document, self.ids[0])['tags'][0]['id'], tag['id'])

    def test_cross_project_and_cross_document_are_rejected(self):
        _, tag = self.create()
        self.runtime.projects.create(1, {'folder': 'Other', 'name': 'Other', 'status': 'active', 'templates': []})
        other_project, other_document = fixture.document('Other', 'other.json')
        self.runtime.editing.import_units(Actor(1), other_project, other_document, [dict(unit_id='one', source_text='Other', target_text='')])
        with self.tags.work() as work:
            other_entry = work.connection.execute('SELECT id FROM translator_editor_entries WHERE document_id=?', (other_document,)).fetchone()[0]
        body = dict(tag_ids=[tag['id']], expected_revision=0, operation_id=uuid4().hex)
        for project, document, entry in [(self.project, other_document, self.ids[0]),
                (self.project, self.document, other_entry), (other_project, other_document, other_entry)]:
            with self.subTest(project=project, entry=entry), self.assertRaises(EditError) as error:
                self.tags.assign(1, project, document, entry, body)
            self.assertEqual(error.exception.code, 'not_found')

    def test_authority_rechecked_before_replaying(self):
        self.runtime.projects.assign(1, self.project, 2, roles=['translator'])
        body, tag = self.create(uid=2)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        with self.assertRaises(EditError):
            self.tags.create(2, self.project, body)
        for actor in (Actor(), Actor(1, guest_key='spoof'), 0, True):
            with self.subTest(actor=actor), self.assertRaises(EditError):
                self.tags.catalog(actor, self.project)

    def test_lock_rejects_new_command_but_confirmed_receipt_is_recoverable(self):
        _, tag = self.create()
        body, accepted = self.assign([tag['id']])
        with self.tags.work(write=True) as work:
            work.connection.execute('UPDATE translator_editor_entries SET is_locked=1 WHERE id=?', (self.ids[0],))
            work.commit()
        self.assertEqual(self.tags.assign(1, self.project, self.document, self.ids[0], body), accepted)
        self.assertFalse(self.tags.read(1, self.project, self.document, self.ids[0])['can_edit'])
        with self.assertRaises(EditError) as error:
            self.assign([], revision=1)
        self.assertEqual(error.exception.code, 'locked')

    def test_tagged_list_bounded_public_projection_and_literal_search(self):
        _, tag = self.create()
        self.assign([tag['id']])
        self.assign([tag['id']], entry=self.ids[1])
        page = self.tags.entries(1, self.project, tag['id'], q='Silver', limit=1)
        self.assertEqual(page['total'], 1)
        self.assertNotIn('last_edited_ip', page['entries'][0])
        self.assertEqual(self.tags.entries(1, self.project, tag['id'], q='%')['total'], 0)
        self.assertEqual(len(self.tags.entries(1, self.project, tag['id'], limit=1, offset=1)['entries']), 1)

    def test_invalid_fields_limits_and_untrusted_provenance(self):
        _, tag = self.create()
        for names in ([tag['id'], tag['id']], ['not-an-id'], [True], [tag['id']] * 21):
            with self.subTest(names=names), self.assertRaises(EditError):
                self.assign(names)
        for body in [dict(name='', color='#a78bfa', operation_id=uuid4().hex),
                     dict(name='X', color='url(evil)', operation_id=uuid4().hex),
                     dict(name='X\x00', color='#a78bfa', operation_id=uuid4().hex),
                     dict(name='X', color='#a78bfa', operation_id=uuid4().hex, actor_id=1)]:
            with self.subTest(body=body), self.assertRaises(EditError):
                self.tags.create(1, self.project, body)
        with self.assertRaises(EditError):
            self.assign([tag['id']], source='user-supplied-provider')
        with self.assertRaises(EditError):
            self.tags.catalog(1, self.project, limit=True)

    def test_conflicting_operation_identity_rejected(self):
        _, tag = self.create()
        body, _ = self.assign([tag['id']])
        with self.assertRaises(EditError) as error:
            self.tags.assign(1, self.project, self.document, self.ids[0], dict(body, tag_ids=[]))
        self.assertEqual(error.exception.code, 'operation_conflict')

    def test_ai_tag_evidence_rechecks_text_revision_but_confirmed_receipt_remains_recoverable(self):
        _, tag = self.create()
        original = fixture.stored_entry(self.ids[0])
        body, accepted = self.assign([tag['id']], source='ai', expected_entry_revision=original['revision'])
        self.runtime.edits.apply(Actor(1), [Edit(self.project, self.document, self.ids[0],
            original['revision'], {'target_text': 'A later human change'})], uuid4().hex)
        self.assertEqual(self.tags.assign(1, self.project, self.document, self.ids[0], body,
            source='ai', expected_entry_revision=original['revision']), accepted)
        with self.assertRaises(EditError) as stale:
            self.assign([], revision=1, source='ai', expected_entry_revision=original['revision'])
        self.assertEqual(stale.exception.code, 'conflict')
        with self.assertRaises(EditError) as altered:
            self.tags.assign(1, self.project, self.document, self.ids[0], body,
                source='ai', expected_entry_revision=original['revision'] + 1)
        self.assertEqual(altered.exception.code, 'operation_conflict')
