"""Disposable SQLite import/portrait contracts; every image is a local fixture."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import partial
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
from scriptneko.adapters.image_validation import validate_upload
from scriptneko.adapters.image_derivatives import ImageDerivatives
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.project_enrichment import EnrichmentWork
from scriptneko.adapters.persistence.projects import DocumentsRepository
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.character_portraits import CharacterPortraits
from scriptneko.services.characters import validate_characters
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.glossary import Glossary
from scriptneko.services.project_configuration import ProjectConfiguration
from scriptneko.services.project_enrichment import ProjectEnrichment
from scriptneko.services.projects import ProjectsService, ProjectError


def picture(color='red'):
    stream = BytesIO()
    Image.new('RGB', (3, 2), color).save(stream, 'PNG')
    return stream.getvalue()


class ProjectEnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'fixture.sqlite'
        migrate(self.db)
        with connect(self.db) as connection:
            connection.executemany('INSERT INTO translator_users(id,username,password_hash,role) VALUES (?,?,?,?)',
                                   [(1, 'admin', 'fixture', 'admin'), (2, 'other-admin', 'fixture', 'admin'),
                                    (3, 'member', 'fixture', 'translator')])
        self.work = partial(EnrichmentWork, self.db)
        self.projects = ProjectsService(self.work)
        self.pid = self.projects.create(1, dict(name='Fixture', folder='Fixture', templates=['fixture']))['id']
        self.other = self.projects.create(1, dict(name='Other', folder='Other', templates=['fixture']))['id']
        with self.work(write=True) as work:
            document = DocumentsRepository(work.connection).ensure(self.pid, 'script.json')
            work.connection.executemany('INSERT INTO translator_editor_entries(document_id,unit_id,source_text,speaker,unit_order) VALUES (?,?,?,?,?)',
                                        [(document, '1', 'Hello', 'Alice', 1), (document, '2', 'Bye', 'Bob', 2),
                                         (document, '3', 'Narration', '', 3)])
            work.commit()
        self.actor = Actor(1)
        self.thumbnails = ImageDerivatives(self.tmp.name).thumbnail
        self.service = ProjectEnrichment(self.work, validate_upload, self.thumbnails)
        self.portraits = CharacterPortraits(self.work, validate_upload, self.thumbnails)
        self.config = ProjectConfiguration(self.work, lambda _: True, lambda: [], lambda: '', lambda *_: {}, Glossary(self.work))
        self.red, self.blue = picture(), picture('blue')

    def proposal(self):
        return dict(source=dict(namespace='catalogue', id='book-1', url='https://example.org/book-1',
                                label='Fixture source', license='Fixture license', snapshot_sha256='a' * 64),
                    characters=[dict(source_id='person-1', target_id=None, name='Alice', gender='F', desc='A source description',
                                     aliases=['Al'], speakers=['Alice'])],
                    story_context='Approved fictional story context',
                    glossary=[dict(term='Alice', translation='Alicja', notes='Approved spelling')],
                    cover=dict(data=self.red, source_url='https://example.org/cover.png'),
                    portraits=[dict(source_id='person-1', data=self.blue, source_url='https://example.org/portrait.png')])

    def preview(self, proposal=None):
        return self.service.preview(self.actor, self.pid, 'fixture-plugin', proposal or self.proposal())

    def apply(self, preview, operation=None):
        return self.service.apply(self.actor, self.pid, 'fixture-plugin', preview['preview_id'], operation or uuid4().hex)

    def test_preview_only_then_atomic_application_and_durable_retry(self):
        before = self.service.read(self.actor, self.pid)
        preview = self.preview()
        self.assertEqual(self.service.read(self.actor, self.pid), before)
        operation = uuid4().hex
        result = self.apply(preview, operation)
        # Imported originals and thumbnail cache are separate; no provider calls
        # or decoding is needed when the reviewed portraits enter the UI.
        images = ImageDerivatives(self.tmp.name)
        with patch.object(images, '_render', side_effect=AssertionError('Import must prepare both thumbnails')):
            self.assertEqual(images.thumbnail(self.red, 'cover')[1], 'image/webp')
            self.assertEqual(images.thumbnail(self.blue, 'portrait')[1], 'image/webp')
        character = result['characters'][0]
        self.assertEqual(character['external_refs'], [dict(namespace='catalogue', id='person-1')])
        self.assertEqual(result['story_context'], 'Approved fictional story context')
        self.assertEqual(result['glossary']['terms'][0]['translation'], 'Alicja')
        self.assertEqual(result['cover']['cover']['sha256'], sha256(self.red).hexdigest())
        self.assertEqual(self.portraits.content(self.actor, self.pid, character['id'])[0], self.blue)
        self.assertEqual(self.apply(preview, operation), result)
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_enrichment_operations').fetchone()[0], 1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM project_enrichment_assets').fetchone()[0], 0)
            self.assertIn('asset_source:cover', result['provenance'][0]['baseline'])
        second = self.preview()
        self.assertEqual(second['changes'], [])
        self.assertEqual(len(self.apply(second)['characters']), 1)

    def test_acknowledged_snapshot_revision_allows_own_current_configuration_save(self):
        self.assertEqual(self.service.read(self.actor, self.pid)['configuration_revision'],
                         self.config.read(1, self.pid)['revision'])
        applied = self.apply(self.preview())
        configured = self.config.read(1, self.pid)
        self.assertEqual(applied['configuration_revision'], configured['revision'])
        saved = self.config.update(1, self.pid, dict(
            revision=applied['configuration_revision'], prompt_mode='custom', prompt='Approved wizard instructions'))
        self.assertEqual(saved['prompt'], 'Approved wizard instructions')
        self.assertEqual(saved['characters'], applied['characters'])

    def test_old_apply_receipt_cannot_adopt_a_newer_external_configuration_revision(self):
        preview = self.preview()
        operation = uuid4().hex
        applied = self.apply(preview, operation)
        external = self.config.update(1, self.pid, dict(
            revision=applied['configuration_revision'], prompt_mode='custom', prompt='New external instructions'))
        replay = self.apply(preview, operation)
        self.assertEqual(replay, applied)
        self.assertNotEqual(replay['configuration_revision'], external['revision'])
        with self.assertRaises(ProjectError) as stale:
            self.config.update(1, self.pid, dict(revision=replay['configuration_revision'],
                prompt_mode='custom', prompt='Old wizard instructions', characters=replay['characters']))
        self.assertEqual(stale.exception.code, 'conflict')
        current = self.config.read(1, self.pid)
        self.assertEqual(current['prompt'], 'New external instructions')
        self.assertEqual(self.service.read(self.actor, self.pid)['configuration_revision'], current['revision'])

    def test_snapshot_configuration_revision_matches_module_scoped_account_read(self):
        from scriptneko.domain.module_access import MODULES
        configured = self.config.read(1, self.pid)
        self.config.update(1, self.pid, dict(revision=configured['revision'],
            prompt_mode='custom', prompt='Administrator translation instructions'))
        with self.work(write=True) as work:
            work.projects.grant(self.pid, 3, 1)
            modules = dict.fromkeys(MODULES, True) | {'translation': False}
            work.connection.execute('INSERT INTO account_module_access VALUES (3,0,?)', (json.dumps(modules),))
            work.commit()
        visible = self.config.read(3, self.pid)
        self.assertEqual(visible['prompt'], '')
        self.assertEqual(self.service.read(Actor(3), self.pid)['configuration_revision'], visible['revision'])
        self.assertNotEqual(visible['revision'], self.config.read(1, self.pid)['revision'])

    def test_rollback_and_lost_ack_do_not_partially_write_or_duplicate(self):
        preview = self.preview()
        before = self.service.read(self.actor, self.pid)
        with patch.object(EnrichmentWork, 'commit', side_effect=sqlite3.OperationalError('simulated')):
            with self.assertRaises(sqlite3.OperationalError):
                self.apply(preview)
        self.assertEqual(self.service.read(self.actor, self.pid), before)
        original = EnrichmentWork.commit
        operation = uuid4().hex
        def lose_ack(work):
            original(work)
            raise sqlite3.OperationalError('lost acknowledgement')
        with patch.object(EnrichmentWork, 'commit', lose_ack):
            with self.assertRaises(sqlite3.OperationalError):
                self.apply(preview, operation)
        confirmed = self.apply(preview, operation)
        self.assertEqual(len(confirmed['characters']), 1)

    def test_actor_plugin_project_expiry_and_current_authority_binding(self):
        preview = self.preview()
        for actor, pid, plugin in [(Actor(2), self.pid, 'fixture-plugin'), (self.actor, self.other, 'fixture-plugin'),
                                   (self.actor, self.pid, 'different-plugin')]:
            with self.assertRaises(EditError) as caught:
                self.service.apply(actor, pid, plugin, preview['preview_id'], uuid4().hex)
            self.assertEqual(caught.exception.code, 'not_found')
        with self.assertRaises(EditError):
            self.service.preview(Actor(3), self.pid, 'fixture-plugin', self.proposal())
        with connect(self.db) as connection:
            connection.execute('UPDATE project_enrichment_previews SET expires_at=0 WHERE id=?', (preview['preview_id'],))
        with self.assertRaises(EditError) as caught:
            self.apply(preview)
        self.assertEqual(caught.exception.code, 'conflict')
        fresh = self.preview()
        with connect(self.db) as connection:
            connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
        with self.assertRaises(EditError) as caught:
            self.apply(fresh)
        self.assertEqual(caught.exception.code, 'forbidden')

    def test_context_aba_and_concurrent_imports_require_new_review(self):
        preview = self.preview()
        with self.work(write=True) as work:
            before = work.projects.get(self.pid).metadata
            work.projects.patch(self.pid, {'info_text': 'temporary edit'})
            work.projects.patch(self.pid, {}, remove=('info_text',))
            self.assertEqual(work.projects.get(self.pid).metadata, before)
            work.commit()
        with self.assertRaises(EditError) as caught:
            self.apply(preview)
        self.assertEqual(caught.exception.code, 'conflict')
        first, second = self.preview(), self.preview()
        def apply(preview):
            try:
                return self.apply(preview)
            except EditError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(apply, (first, second)))
        self.assertEqual(sum(isinstance(result, dict) for result in results), 1)
        self.assertIn('conflict', results)

    def test_source_update_preserves_local_character_alias_glossary_and_portrait_edits(self):
        result = self.apply(self.preview())
        cid = result['characters'][0]['id']
        config = self.config.read(1, self.pid)
        characters = config['characters']
        characters[0].update(desc='Local review', aliases=['Locally chosen'])
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=characters))
        image = self.portraits.read(self.actor, self.pid, cid)
        self.portraits.upload(self.actor, self.pid, cid, dict(revision=image['revision'], operation_id=uuid4().hex), BytesIO(self.red))
        glossary = Glossary(self.work).read(self.actor, self.pid)
        glossary['terms'][0]['notes'] = 'Local note'
        Glossary(self.work).replace(self.actor, self.pid, dict(revision=glossary['revision'], terms=glossary['terms']))
        proposal = self.proposal()
        proposal['characters'][0].update(desc='Changed upstream', aliases=['Upstream alias'], gender='M')
        proposal['glossary'][0].update(notes='Changed upstream note', translation='Alicja Nowa')
        preview = self.preview(proposal)
        self.assertTrue(any(row['reason'] == 'local_change' for row in preview['conflicts']))
        result = self.apply(preview)
        self.assertEqual(result['characters'][0]['desc'], 'Local review')
        self.assertEqual(result['characters'][0]['aliases'], ['Locally chosen'])
        self.assertEqual(result['characters'][0]['gender'], 'M')
        self.assertEqual(result['glossary']['terms'][0]['notes'], 'Local note')
        self.assertEqual(result['glossary']['terms'][0]['translation'], 'Alicja Nowa')
        self.assertEqual(self.portraits.content(self.actor, self.pid, cid)[0], self.red)

    def test_first_import_fills_empty_and_explicit_replacement_is_reviewed(self):
        proposal = self.proposal()
        self.apply(self.preview(proposal))
        config = self.config.read(1, self.pid)
        config['characters'][0]['name'] = 'User naming'
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=config['characters']))
        proposal['replace'] = ['character:person-1:name']
        preview = self.preview(proposal)
        self.assertTrue(any(change['before'] == 'User naming' for change in preview['changes']))
        self.assertEqual(self.apply(preview)['characters'][0]['name'], 'Alice')

    def test_local_clearing_is_an_edit_and_never_refilled_by_source_refresh(self):
        result = self.apply(self.preview())
        cid = result['characters'][0]['id']
        config = self.config.read(1, self.pid)
        config['characters'][0].update(desc='', aliases=[], gender='N')
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=config['characters'], story_context=''))
        portrait = self.portraits.read(self.actor, self.pid, cid)
        self.portraits.remove(self.actor, self.pid, cid, dict(revision=portrait['revision'], operation_id=uuid4().hex))
        result = self.apply(self.preview())
        self.assertEqual(result['characters'][0]['desc'], '')
        self.assertEqual(result['characters'][0]['aliases'], [])
        self.assertEqual(result['characters'][0]['gender'], 'N')
        self.assertEqual(result['story_context'], '')
        self.assertIsNone(self.portraits.read(self.actor, self.pid, cid)['portrait'])

    def test_unselected_fields_do_not_erase_previously_approved_source_context(self):
        self.apply(self.preview())
        proposal = self.proposal()
        proposal['characters'][0].update(selected_fields=['name', 'speakers'], desc='', aliases=[], gender='N')
        result = self.apply(self.preview(proposal))
        self.assertEqual(result['characters'][0]['desc'], 'A source description')
        self.assertEqual(result['characters'][0]['aliases'], ['Al'])
        self.assertEqual(result['characters'][0]['gender'], 'F')

    def test_existing_character_refresh_preserves_local_aliases_and_speakers_without_claiming_them(self):
        cid = uuid4().hex
        config = self.config.read(1, self.pid)
        character = dict(id=cid, name='Alice', gender='N', desc='', aliases=['Local alias'], speakers=['Bob'], external_refs=[])
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=[character]))
        proposal = self.proposal()
        proposal['characters'][0]['target_id'] = cid
        first = self.apply(self.preview(proposal))
        self.assertEqual(first['characters'][0]['aliases'], ['Local alias', 'Al'])
        self.assertEqual(first['characters'][0]['speakers'], ['Bob', 'Alice'])
        baseline = first['provenance'][0]['baseline']
        self.assertEqual(baseline[f'character:{cid}:aliases'], dict(
            source_values=['Al'], owned_values=['Al'], approved_values=['Local alias', 'Al']))
        self.assertEqual(baseline[f'character:{cid}:speakers']['owned_values'], ['Alice'])
        proposal['characters'][0]['aliases'] = ['Changed source alias']
        preview = self.preview(proposal)
        self.assertFalse(preview['conflicts'])
        refreshed = self.apply(preview)
        self.assertEqual(refreshed['characters'][0]['aliases'], ['Local alias', 'Changed source alias'])
        self.assertEqual(refreshed['characters'][0]['speakers'], ['Bob', 'Alice'])
        proposal['characters'][0]['speakers'] = []
        refreshed = self.apply(self.preview(proposal))
        self.assertEqual(refreshed['characters'][0]['speakers'], ['Bob'])

    def test_equal_preexisting_local_alias_does_not_become_source_owned(self):
        cid = uuid4().hex
        config = self.config.read(1, self.pid)
        character = dict(id=cid, name='Alice', gender='N', desc='', aliases=['Al'], speakers=['Alice'], external_refs=[])
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=[character]))
        proposal = self.proposal()
        proposal['characters'][0]['target_id'] = cid
        first = self.apply(self.preview(proposal))
        self.assertEqual(first['provenance'][0]['baseline'][f'character:{cid}:aliases']['owned_values'], [])
        proposal['characters'][0]['aliases'] = ['Source replacement']
        proposal['characters'][0]['speakers'] = []
        refreshed = self.apply(self.preview(proposal))
        self.assertEqual(refreshed['characters'][0]['aliases'], ['Al', 'Source replacement'])
        self.assertEqual(refreshed['characters'][0]['speakers'], ['Alice'])

    def test_shared_list_contribution_is_removed_only_after_both_sources_withdraw_it(self):
        first = self.proposal()
        character = self.apply(self.preview(first))['characters'][0]
        second = self.proposal()
        second['source']['id'] = 'book-2'
        second['source']['url'] = 'https://example.org/book-2'
        second['characters'][0]['target_id'] = character['id']
        self.apply(self.preview(second))
        for proposal in (first, second):
            proposal['characters'][0].update(aliases=[], speakers=[])
        initial_withdrawal = self.preview(first)
        self.assertEqual(initial_withdrawal['conflicts'], [])
        preserved = self.apply(initial_withdrawal)['characters'][0]
        self.assertEqual(preserved['aliases'], ['Al'])
        self.assertEqual(preserved['speakers'], ['Alice'])
        final_withdrawal = self.preview(second)
        self.assertEqual(final_withdrawal['conflicts'], [])
        removed = self.apply(final_withdrawal)['characters'][0]
        self.assertEqual(removed['aliases'], [])
        self.assertEqual(removed['speakers'], [])

    def test_local_list_edits_and_clearing_require_explicit_reviewed_replacement(self):
        cid = uuid4().hex
        config = self.config.read(1, self.pid)
        character = dict(id=cid, name='Alice', gender='N', desc='', aliases=['Local alias'], speakers=['Bob'], external_refs=[])
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=[character]))
        proposal = self.proposal()
        proposal['characters'][0]['target_id'] = cid
        self.apply(self.preview(proposal))
        for aliases, speakers in [(['Manual revision'], ['Bob']), ([], [])]:
            with self.subTest(aliases=aliases, speakers=speakers):
                config = self.config.read(1, self.pid)
                config['characters'][0].update(aliases=aliases, speakers=speakers)
                self.config.update(1, self.pid, dict(revision=config['revision'], characters=config['characters']))
                preview = self.preview(proposal)
                self.assertEqual({row['field'] for row in preview['conflicts'] if row['reason'] == 'local_change'},
                                 {f'character:{cid}:aliases', f'character:{cid}:speakers'})
                self.apply(preview)
                current = self.service.read(self.actor, self.pid)['characters'][0]
                self.assertEqual(current['aliases'], aliases)
                self.assertEqual(current['speakers'], speakers)
        proposal['replace'] = ['character:person-1:aliases', 'character:person-1:speakers']
        preview = self.preview(proposal)
        self.assertFalse(preview['conflicts'])
        self.assertTrue(any(row['field'] == f'character:{cid}:aliases' and row['before'] == [] for row in preview['changes']))
        result = self.apply(preview)
        self.assertEqual(result['characters'][0]['aliases'], ['Al'])
        self.assertEqual(result['characters'][0]['speakers'], ['Alice'])
        self.assertEqual(result['provenance'][0]['baseline'][f'character:{cid}:aliases']['owned_values'], ['Al'])

    def test_noop_source_import_advances_revision_and_fences_older_preview_provenance(self):
        self.apply(self.preview())
        config = self.config.read(1, self.pid)
        config['characters'][0]['desc'] = 'Local review'
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=config['characters']))
        adopting_local = self.proposal()
        adopting_local['characters'][0]['desc'] = 'Local review'
        stale = self.preview(adopting_local)
        upstream = self.proposal()
        upstream['characters'][0]['desc'] = 'New upstream description'
        upstream['source'].update(snapshot_sha256='b' * 64, label='Newer source snapshot')
        newer = self.preview(upstream)
        before = self.service.read(self.actor, self.pid)
        applied = self.apply(newer)
        self.assertEqual(applied['characters'], before['characters'])
        self.assertEqual(applied['story_context'], before['story_context'])
        self.assertEqual(applied['glossary'], before['glossary'])
        self.assertEqual(applied['cover'], before['cover'])
        self.assertNotEqual(applied['revision'], before['revision'])
        with self.assertRaises(EditError) as caught:
            self.apply(stale)
        self.assertEqual(caught.exception.code, 'conflict')
        state = self.service.read(self.actor, self.pid)
        self.assertEqual(state['provenance'][0]['source']['snapshot_sha256'], 'b' * 64)
        refreshed = self.apply(self.preview(upstream))
        self.assertEqual(refreshed['characters'][0]['desc'], 'Local review')

    def test_import_clock_prevents_source_aba_even_if_timestamp_is_fixed(self):
        self.apply(self.preview())
        config = self.config.read(1, self.pid)
        config['characters'][0]['desc'] = 'Local review'
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=config['characters']))
        stale = self.preview()
        first = self.proposal()
        second = self.proposal()
        second['source']['snapshot_sha256'] = 'b' * 64
        with patch('scriptneko.adapters.persistence.project_enrichment.time', return_value=123.0):
            state_a = self.apply(self.preview(first))
            self.apply(self.preview(second))
            state_restored = self.apply(self.preview(first))
        self.assertEqual(state_a['provenance'], state_restored['provenance'])
        self.assertNotEqual(state_a['revision'], state_restored['revision'])
        with self.assertRaises(EditError) as caught:
            self.apply(stale)
        self.assertEqual(caught.exception.code, 'conflict')

    def test_cannot_steal_speaker_duplicate_identity_or_import_invalid_assets(self):
        proposal = self.proposal()
        proposal['characters'].append(dict(source_id='person-2', target_id=None, name='Other Alice', gender='N', desc='', aliases=[], speakers=['Alice']))
        with self.assertRaises(EditError):
            self.preview(proposal)
        for mutation in [lambda p: p['cover'].update(data=b'not an image'),
                         lambda p: p['portraits'][0].update(source_id='unselected'),
                         lambda p: p['characters'][0].update(speakers=['Unknown']),
                         lambda p: p['source'].update(url='file:///private'),
                         lambda p: p.update(replace=['not-a-selection'])]:
            proposal = self.proposal()
            mutation(proposal)
            with self.assertRaises(EditError):
                self.preview(proposal)
        self.assertEqual(self.service.read(self.actor, self.pid)['characters'], [])

    def test_portrait_cas_tombstone_and_receipt_survive_character_delete_restore(self):
        result = self.apply(self.preview())
        character = result['characters'][0]
        cid = character['id']
        original = self.portraits.read(self.actor, self.pid, cid)
        config = self.config.read(1, self.pid)
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=[]))
        config = self.config.read(1, self.pid)
        self.config.update(1, self.pid, dict(revision=config['revision'], characters=[character]))
        current = self.portraits.read(self.actor, self.pid, cid)
        self.assertIsNone(current['portrait'])
        self.assertNotEqual(original['revision'], current['revision'])
        with self.assertRaises(EditError) as caught:
            self.portraits.upload(self.actor, self.pid, cid, dict(revision=original['revision'], operation_id=uuid4().hex), BytesIO(self.red))
        self.assertEqual(caught.exception.code, 'conflict')
        operation = uuid4().hex
        written = self.portraits.upload(self.actor, self.pid, cid, dict(revision=current['revision'], operation_id=operation), BytesIO(self.red))
        self.assertEqual(self.portraits.upload(self.actor, self.pid, cid, dict(revision=current['revision'], operation_id=operation), BytesIO(self.red)), written)
        self.assertEqual(len(self.portraits.list(self.actor, self.pid)['characters']), 1)

    def test_migration_preserves_duplicate_names_and_narrator_without_dual_model(self):
        path = Path(self.tmp.name) / 'historical.sqlite'
        upgrade = next(index for index, migration in enumerate(MIGRATIONS)
                       if migration.name == 'canonical-characters-and-project-enrichment')
        migrate(path, migrations=MIGRATIONS[:upgrade])
        metadata = dict(name='Historical', folder='Historical', templates=['fixture'],
                        _configuration=dict(version=2, prompt='Original prompt', characters=[
                            dict(name='Same', gender='M', desc='First'), dict(name='Same', gender='F', desc='Second'),
                            dict(name='', gender='N', desc='Narrator')]), _glossaries=dict(version=2, pairs={}))
        with connect(path) as connection:
            connection.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                               ('a' * 32, 'Historical', 'historical', json.dumps(metadata)))
        self.assertEqual(migrate(path), len(MIGRATIONS) - upgrade)
        with EnrichmentWork(path) as work:
            bundle = work.projects.get('a' * 32).metadata['_configuration']
            self.assertEqual(bundle['version'], 3)
            self.assertEqual([row['desc'] for row in bundle['characters']], ['First', 'Second', 'Narrator'])
            self.assertEqual([row['speakers'] for row in bundle['characters']], [[], [], ['']])
            self.assertEqual(len({row['id'] for row in bundle['characters']}), 3)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM character_migration_reports').fetchone()[0], 1)
        self.assertEqual(migrate(path), 0)

    def test_portrait_adoption_is_once_only_and_preserves_unconfigured_source_owner(self):
        from scriptneko.adapters.speaker_avatars import destination
        from scriptneko.bootstrap.character_portraits import migrate_character_portraits
        projects = Path(self.tmp.name) / 'projects'
        old = destination(projects / 'Fixture' / 'postacie', 'Alice')
        old.parent.mkdir(parents=True)
        old.write_bytes(self.red)
        migrate_character_portraits(self.work, projects)
        state = self.service.read(self.actor, self.pid)
        char = state['characters'][0]
        self.assertEqual(char['speakers'], ['Alice'])
        self.assertEqual(self.portraits.content(self.actor, self.pid, char['id'])[0], self.red)
        with patch('scriptneko.bootstrap.character_portraits.SpeakerImages.read', side_effect=AssertionError('No historical reads')):
            migrate_character_portraits(self.work, projects)
        self.assertEqual(old.read_bytes(), self.red)
        with self.work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM character_portrait_adoptions').fetchone()[0], 2)

    def test_blocked_historical_character_context_does_not_abort_healthy_schema_upgrade(self):
        path = Path(self.tmp.name) / 'blocked-context.sqlite'
        upgrade = next(index for index, migration in enumerate(MIGRATIONS)
                       if migration.name == 'canonical-characters-and-project-enrichment')
        migrate(path, migrations=MIGRATIONS[:upgrade])
        with connect(path) as connection:
            for index, name in enumerate(('Healthy', 'Blocked')):
                metadata = dict(name=name, folder=name, templates=['fixture'],
                    _configuration=dict(version=2, prompt='', characters=[] if index == 0 else [dict(name=[], gender='N', desc='')]),
                    _glossaries=dict(version=2, pairs={}))
                connection.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                                   (str(index) * 32, name, name.lower(), json.dumps(metadata)))
        self.assertEqual(migrate(path), len(MIGRATIONS) - upgrade)
        with EnrichmentWork(path) as work:
            self.assertEqual(work.projects.get('0' * 32).metadata['_configuration']['version'], 3)
            self.assertEqual(work.projects.get('1' * 32).metadata['_configuration']['version'], 2)
            self.assertEqual(work.connection.execute("SELECT count(*) FROM character_migration_reports WHERE kind='invalid_character_context'").fetchone()[0], 1)

    def test_unpublished_archive_import_captures_known_characters_without_dialogues(self):
        from scriptneko.bootstrap.character_portraits import capture_project_character_portraits
        config = self.config.read(1, self.other)
        char = dict(id=uuid4().hex, name='Alice', gender='F', desc='', aliases=[], speakers=['Alice'], external_refs=[])
        self.config.update(1, self.other, dict(revision=config['revision'], characters=[char]))
        content = Path(self.tmp.name) / 'archive'
        (content / 'postacie').mkdir(parents=True)
        (content / 'postacie' / 'Alice.png').write_bytes(self.blue)
        with self.work(write=True) as work:
            capture_project_character_portraits(work, work.projects.get(self.other), content)
            work.commit()
        self.assertEqual(self.portraits.content(self.actor, self.other, char['id'])[0], self.blue)

    def test_bad_context_project_does_not_block_other_portrait_adoption(self):
        from scriptneko.bootstrap.character_portraits import migrate_character_portraits
        with self.work(write=True) as work:
            work.projects.patch(self.other, {'_configuration': None})
            work.commit()
        migrate_character_portraits(self.work, Path(self.tmp.name) / 'projects')
        with self.work() as work:
            self.assertIsNotNone(work.connection.execute('SELECT 1 FROM character_portrait_adoptions WHERE project_id=?', (self.pid,)).fetchone())
            self.assertIsNone(work.connection.execute('SELECT 1 FROM character_portrait_adoptions WHERE project_id=?', (self.other,)).fetchone())

    def test_explicit_historical_assignment_preserves_canonical_image_and_tombstone(self):
        from scriptneko.adapters.speaker_avatars import destination
        from scriptneko.bootstrap.character_portraits import adopt_resolved_portrait
        result = self.apply(self.preview())
        cid = result['characters'][0]['id']
        projects = Path(self.tmp.name) / 'projects'
        old = destination(projects / 'Fixture' / 'postacie', 'Alice')
        old.parent.mkdir(parents=True)
        old.write_bytes(self.red)
        evidence = adopt_resolved_portrait(self.work, projects, self.pid, 'Alice', import_id=99)
        self.assertEqual(evidence['action'], 'keep_canonical')
        self.assertEqual(self.portraits.content(self.actor, self.pid, cid)[0], self.blue)
        current = self.portraits.read(self.actor, self.pid, cid)
        self.portraits.remove(self.actor, self.pid, cid, dict(revision=current['revision'], operation_id=uuid4().hex))
        evidence = adopt_resolved_portrait(self.work, projects, self.pid, 'Alice', import_id=99)
        self.assertEqual(evidence['action'], 'keep_canonical')
        self.assertIsNone(self.portraits.read(self.actor, self.pid, cid)['portrait'])


if __name__ == '__main__':
    unittest.main()
