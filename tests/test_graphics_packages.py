"""Real graph round trips and malicious edits in disposable local packages."""
from functools import partial
from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_project_packages as package_fixture
from scriptneko.adapters.graphic_images import GraphicImages
from scriptneko.adapters.image_derivatives import ImageDerivatives
from scriptneko.adapters.persistence.project_graphics import GraphicsWork
from scriptneko.adapters.persistence.tasks import TasksWork
from scriptneko.adapters.task_attachment_archives import TaskAttachmentArchive
from scriptneko.services.edits import Actor
from scriptneko.services.project_graphics import ProjectGraphics
from scriptneko.services.tasks import Tasks
from scriptneko.project_packages import PackageError
from scriptneko.project_packages import graphics


class GraphicsPackageTests(unittest.TestCase):
    export = package_fixture.ProjectPackagesTests.export
    destination = package_fixture.ProjectPackagesTests.destination

    def setUp(self):
        package_fixture.ProjectPackagesTests.setUp(self)
        self.conn.execute('PRAGMA foreign_keys=OFF')
        old, self.project = self.project, uuid4().hex
        self.conn.execute('UPDATE projects SET id=? WHERE id=?', (self.project, old))
        self.conn.execute('UPDATE documents SET project_id=? WHERE project_id=?', (self.project, old))
        self.metadata['allow_graphics'] = True
        self.conn.execute('UPDATE projects SET metadata=? WHERE id=?', (json.dumps(self.metadata), self.project))
        self.conn.commit()
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.service = ProjectGraphics(partial(GraphicsWork,self.database),
            GraphicImages(ImageDerivatives(self.root)), Tasks(partial(TasksWork,self.database),archives=TaskAttachmentArchive()))
        self.actor = Actor(1)

    def seed_graphic(self):
        created = self.service.import_asset(self.actor,self.project,
            dict(operation_id=uuid4().hex,name='Menu',game_path='ui/menu.png',source_text='Play'),
            BytesIO(package_fixture.tiny_png('yellow')),'menu.png')
        g, v = created['graphic'], created['version']
        localized = self.service.upload_version(self.actor,self.project,g['id'],
            dict(operation_id=uuid4().hex,expected_revision=g['revision'],kind='localized',locale='pl',source_version_id=v['id']),
            BytesIO(package_fixture.tiny_png('black')),'menu-pl.png')['version']
        self.service.localization(self.actor,self.project,g['id'],'pl',
            dict(operation_id=uuid4().hex,expected_revision=1,target_text='Graj',notes='N'*10001))
        self.service.review(self.actor,self.project,g['id'],localized['id'],
            dict(operation_id=uuid4().hex,expected_revision=0,expected_source_version_id=v['id'],state='in_review'))
        self.service.review(self.actor,self.project,g['id'],localized['id'],
            dict(operation_id=uuid4().hex,expected_revision=1,expected_source_version_id=v['id'],state='approved'))
        comment = self.service.add_comment(self.actor,self.project,g['id'],
            dict(operation_id=uuid4().hex,body='Review <script>plain text</script>',version_id=localized['id']))['comment']
        tag = self.service.create_tag(self.actor,self.project,dict(operation_id=uuid4().hex,name='UI',color='blue'))['tag']
        self.service.assign_tags(self.actor,self.project,g['id'],dict(operation_id=uuid4().hex,expected_revision=0,tag_ids=[tag['id']]))
        linked = self.service.task(self.actor,self.project,g['id'],dict(operation_id=uuid4().hex,
            version_id=localized['id'],comment_id=comment['id'],task=dict(title='Check menu',category='other',assign_everyone=True)))
        return g, linked['link']['task_id']

    def seed_reaffirmed_approval(self):
        graphic, _ = self.seed_graphic()
        current = self.service.read(self.actor, self.project, graphic['id'])['graphic']
        previous = current['localization']['current_version_id']
        uploaded = self.service.upload_version(self.actor, self.project, graphic['id'],
            dict(operation_id=uuid4().hex, expected_revision=current['revision'], kind='localized',
                 locale='pl', source_version_id=current['current_source_version_id']),
            BytesIO(package_fixture.tiny_png('green')), 'menu-new-pl.png')
        newest = uploaded['version']['id']
        # Reapprove an earlier delivery after the newest version was approved.
        # Selecting the already-approved current image must restore its proof.
        for version, states in ((newest, ('in_review', 'approved')),
                                (previous, ('changes_requested', 'in_review', 'approved'))):
            for state in states:
                detail = self.service.version(self.actor, self.project, graphic['id'], version)['version']
                self.service.review(self.actor, self.project, graphic['id'], version,
                    dict(operation_id=uuid4().hex, expected_revision=detail['review_revision'],
                         expected_source_version_id=current['current_source_version_id'], state=state,
                         reason='Recheck earlier delivery' if state == 'changes_requested' else ''))
        current = self.service.read(self.actor, self.project, graphic['id'])['graphic']
        local = current['localization']
        self.assertEqual(local['approved_version_id'], previous)
        self.service.localization(self.actor, self.project, graphic['id'], 'pl',
            dict(operation_id=uuid4().hex, expected_revision=local['revision'], status='approved',
                 expected_graphic_revision=current['revision'],
                 expected_source_version_id=current['current_source_version_id'],
                 expected_version_id=newest, expected_review_revision=local['current_review_revision']))
        return graphic['id'], previous, newest

    def test_reaffirmed_approval_history_remaps_exact_version_references_and_reexports(self):
        graphic, previous, newest = self.seed_reaffirmed_approval()
        package = self.export()
        original = next(row for row in package.sections['project_graphic_activity']
                        if row['action'] == 'approval_reaffirmed')
        self.assertEqual(original['version_id'], newest)
        self.assertEqual(original['changes'], {'before': previous, 'after': newest})
        target = self.destination()
        project_id = uuid4().hex
        maps = self.engine.apply(target, package, project_id=project_id, folder='ReaffirmedCopy').id_maps
        saved = target.execute("SELECT version_id,changes FROM project_graphic_activity WHERE action='approval_reaffirmed'").fetchone()
        self.assertEqual(saved['version_id'], maps['project_graphic_versions'][newest])
        self.assertEqual(json.loads(saved['changes']),
                         {key: maps['project_graphic_versions'][value] for key, value in original['changes'].items()})
        second = self.engine.export(target, project_id, self.root / 'reaffirmed-copy.zip',
            project_root=self.folder, recipes={'fixture': package_fixture.RECIPE}, effective_prompt='Inherited instructions')
        copied = self.engine.preview(second.path)
        self.assertEqual(next(row for row in copied.sections['project_graphic_activity']
                              if row['action'] == 'approval_reaffirmed')['changes'], json.loads(saved['changes']))
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])

    def test_new_graphics_activity_rejects_malformed_statuses_and_version_references(self):
        from copy import deepcopy
        graphic, previous, newest = self.seed_reaffirmed_approval()
        current = self.service.read(self.actor, self.project, graphic)['graphic']
        self.service.upload_version(self.actor, self.project, graphic,
            dict(operation_id=uuid4().hex, expected_revision=current['revision'], kind='source', locale='ja'),
            BytesIO(package_fixture.tiny_png('cyan')), 'updated-original.png')
        package = self.export()
        graphs = {name: {row['id']: row for row in package.sections.get(name, [])} for name in graphics.TABLES}
        status = next(row for row in package.sections['project_graphic_activity']
                      if row['action'] == 'localization_status_updated')
        approval = next(row for row in package.sections['project_graphic_activity']
                        if row['action'] == 'approval_reaffirmed')
        self.assertEqual(status['changes'], dict(locale='pl', reason='source_changed',
            changes={'status': {'before': 'approved', 'after': 'todo'}}))
        mutations = [
            (status, lambda row: row.update(action='unknown_activity')),
            (status, lambda row: row.update(version_id=current['current_source_version_id'])),
            (status, lambda row: row['changes'].update(locale='ja')),
            (status, lambda row: row['changes'].update(reason='unknown')),
            (status, lambda row: row['changes'].update(changes=[])),
            (status, lambda row: row['changes']['changes']['status'].update(after='approved')),
            (status, lambda row: row['changes']['changes']['status'].update(before='not-a-status')),
            (approval, lambda row: row['changes'].update(after=previous)),
            (approval, lambda row: row['changes'].update(before=newest)),
            (approval, lambda row: row['changes'].update(before=current['current_source_version_id'])),
            (approval, lambda row: row['changes'].update(before=uuid4().hex)),
            (approval, lambda row: row['changes'].update(before=[])),
            (approval, lambda row: row['changes'].update(unexpected=True)),
        ]
        for original, mutate in mutations:
            row = deepcopy(original)
            mutate(row)
            with self.subTest(action=original['action'], changes=row), self.assertRaises(PackageError):
                graphics.validate_activity(row, graphs, {})
        # Literal comment history remains exact even if its text equals a UUID.
        literal = dict(comment_id='c' * 32, before=previous, after=newest)
        self.assertEqual(graphics.remap_json('project_graphic_activity', 'changes', literal,
            {'project_graphic_comments': {'c' * 32: 'd' * 32},
             'project_graphic_versions': {previous: 'e' * 32, newest: 'f' * 32}}, action='comment_edited'),
            literal | {'comment_id': 'd' * 32})

    def test_all_graphics_sections_bytes_people_and_links_round_trip(self):
        graphic, _ = self.seed_graphic()
        package = self.export()
        target = self.destination()
        maps = self.engine.apply(target, package, project_id='destination',folder='Destination')
        for table in graphics.TABLES:
            self.assertEqual(target.execute('SELECT count(*) FROM '+table).fetchone()[0],len(package.sections[table]),table)
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')),[])
        source_hashes = sorted(row[0] for row in self.conn.execute('SELECT sha256 FROM project_graphic_blobs'))
        self.assertEqual(source_hashes,sorted(row[0] for row in target.execute('SELECT sha256 FROM project_graphic_blobs')))
        row = target.execute('SELECT * FROM project_graphic_localizations').fetchone()
        self.assertEqual((row['target_text'],len(row['notes']),row['status']),('Graj',10001,'approved'))
        self.assertNotEqual(row['graphic_id'],graphic['id'])
        self.assertIsNone(target.execute('SELECT created_by FROM project_graphics').fetchone()[0])
        self.assertGreaterEqual(target.execute('SELECT count(*) FROM package_attributions WHERE table_name LIKE ? ',('project_graphic%',)).fetchone()[0],9)
        self.assertEqual(target.execute('SELECT count(*) FROM project_graphic_operations').fetchone()[0],0)
        self.assertTrue(maps)

    def test_composer_graphic_references_rebind_in_all_four_portable_fields(self):
        graphic, task_id = self.seed_graphic()
        source_id, foreign_id = graphic['id'], uuid4().hex

        def body(link_id):
            return (f'See ${link_id}; foreign ${foreign_id}.\n'
                    f'Code `${source_id}`; escaped \\${source_id}; prefixed 漢${source_id}.\n'
                    f'~~~text\n${source_id}\n~~~\n'
                    f'Again (${link_id}); suffix ${source_id}x.')

        original = body(source_id)
        self.conn.execute('UPDATE translator_tasks SET body=?,title=? WHERE id=?',
                          (original, 'Literal title $' + source_id, task_id))
        reply_id = self.conn.execute('INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,1,?)',
                                     (task_id, original)).lastrowid
        comment_id = self.conn.execute('SELECT id FROM project_graphic_comments').fetchone()[0]
        self.conn.execute('UPDATE project_graphic_comments SET body=? WHERE id=?', (original, comment_id))
        dialogue_comment_id = self.conn.execute(
            "INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',10,1,?)",
            (original,)).lastrowid
        self.conn.execute('UPDATE translator_editor_entries SET source_text=?,target_text=? WHERE id=10',
                          ('Source $' + source_id, 'Target $' + source_id))
        self.conn.execute('UPDATE project_graphics SET description=? WHERE id=?',
                          ('Instructions $' + source_id, source_id))
        self.conn.commit()

        package = self.export()
        target = self.destination()
        imported = self.engine.apply(target, package, project_id=uuid4().hex, folder='ReferencesCopy')
        destination_id = imported.id_maps['project_graphics'][source_id]
        self.assertNotEqual(destination_id, source_id)
        expected = body(destination_id)
        for table, field, source_row in (
            ('translator_tasks', 'body', task_id),
            ('translator_task_comments', 'body', reply_id),
            ('project_graphic_comments', 'body', comment_id),
            ('translator_comments', 'comment_text', dialogue_comment_id),
        ):
            with self.subTest(table=table):
                row_id = imported.id_maps[table][source_row]
                self.assertEqual(target.execute(f'SELECT {field} FROM {table} WHERE id=?', (row_id,)).fetchone()[0], expected)
                exported = next(row for row in package.sections[table] if row['id'] == source_row)
                self.assertEqual(exported[field], original)
                self.assertEqual(self.conn.execute(f'SELECT {field} FROM {table} WHERE id=?', (source_row,)).fetchone()[0], original)
        self.assertEqual(target.execute('SELECT title FROM translator_tasks').fetchone()[0], 'Literal title $' + source_id)
        entry = target.execute('SELECT source_text,target_text FROM translator_editor_entries WHERE id=?',
                               (imported.id_maps['translator_editor_entries'][10],)).fetchone()
        self.assertEqual(tuple(entry), ('Source $' + source_id, 'Target $' + source_id))
        self.assertEqual(target.execute('SELECT description FROM project_graphics').fetchone()[0], 'Instructions $' + source_id)
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])

    def test_deleted_localized_version_and_referenced_bytes_survive_round_trip(self):
        graphic,task_id=self.seed_graphic()
        detail=self.service.read(self.actor,self.project,graphic['id'])
        version=detail['graphic']['localization']['current_version_id']
        descriptor=self.service.version(self.actor,self.project,graphic['id'],version)['version']
        self.service.delete_version(self.actor,self.project,graphic['id'],version,dict(operation_id=uuid4().hex,
            expected_revision=detail['graphic']['revision'],expected_review_revision=descriptor['review_revision'],
            expected_localization_revision=detail['graphic']['localization']['revision']))
        package=self.export();target=self.destination()
        imported=self.engine.apply(target,package,project_id=uuid4().hex,folder='DeletedVersionCopy')
        new_id=imported.id_maps['project_graphic_versions'][version]
        deleted=target.execute('SELECT version_id FROM project_graphic_version_deletions').fetchone()[0]
        self.assertEqual(new_id,deleted)
        self.assertEqual(target.execute('SELECT version_id FROM task_graphic_links').fetchone()[0],new_id)
        local=target.execute('SELECT current_version_id,approved_version_id,status FROM project_graphic_localizations').fetchone()
        self.assertEqual(tuple(local),(None,None,'todo'))
        row=target.execute('''SELECT b.content FROM project_graphic_versions v JOIN project_graphic_blobs b ON b.id=v.blob_id
            WHERE v.id=?''',(new_id,)).fetchone()
        self.assertEqual(row[0],package_fixture.tiny_png('black'))
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')),[])

    def test_deleted_task_history_becomes_explicit_detached_evidence(self):
        _, task_id = self.seed_graphic()
        self.conn.execute('DELETE FROM translator_tasks WHERE id=?',(task_id,))
        self.conn.commit()
        package = self.export()
        history = next(row for row in package.sections['project_graphic_activity'] if row['action']=='task_linked')
        self.assertEqual(history['changes']['task_id'],None)
        self.assertTrue(history['changes']['task_deleted'])
        target = self.destination()
        self.engine.apply(target,package,project_id='deleted-task-copy',folder='DeletedTaskCopy')
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')),[])

    def test_import_rechecks_installation_blob_quota_before_any_project_insert(self):
        self.seed_graphic()
        package=self.export()
        target=self.destination()
        with patch('scriptneko.domain.project_graphics.MAX_GLOBAL_BYTES',1):
            with self.assertRaises(PackageError) as rejected:
                self.engine.apply(target,package,project_id='quota-copy',folder='QuotaCopy')
            self.assertEqual(rejected.exception.code,'too_large')
        self.assertEqual(target.execute('SELECT count(*) FROM projects').fetchone()[0],0)
        self.assertEqual(target.execute('SELECT count(*) FROM project_graphic_blobs').fetchone()[0],0)

    def test_cross_asset_versions_and_path_traversal_rejected(self):
        from copy import deepcopy
        self.seed_graphic()
        package = self.export()
        for change in ('path','source','size','dimensions'):
            sections=deepcopy(package.sections)
            if change=='path': sections['project_graphics'][0]['game_path']='../escape.png'
            if change=='source': sections['project_graphic_versions'][1]['source_version_id']=uuid4().hex
            if change=='size': sections['project_graphic_blobs'][0]['size']+=1
            if change=='dimensions': sections['project_graphic_blobs'][0]['width']=8193
            with self.assertRaises(PackageError,msg=change):
                graphics.validate_sections(sections,package.manifest['source'],package.manifest['files'])

    def test_purged_version_evidence_has_the_same_bounds_without_a_blob(self):
        from copy import deepcopy
        self.seed_graphic()
        package=self.export()
        original=deepcopy(package.sections)
        broken=deepcopy(original)
        broken['project_graphics'][0].update(purged=1,archived=1)
        with self.assertRaises(PackageError):
            graphics.validate_sections(broken,package.manifest['source'],package.manifest['files'])
        original['project_graphic_blobs']=[]
        original['project_graphics'][0].update(purged=1,archived=1)
        for version in original['project_graphic_versions']: version['blob_id']=None
        graphics.validate_sections(original,package.manifest['source'],package.manifest['files'])
        for field,value in (('width',8193),('height',8193),('size',0),('size',32*1024*1024+1),('sha256','invalid'),('mime','text/html')):
            broken=deepcopy(original)
            broken['project_graphic_versions'][0][field]=value
            with self.assertRaises(PackageError,msg=field):
                graphics.validate_sections(broken,package.manifest['source'],package.manifest['files'])


class GraphicReferenceTextTests(unittest.TestCase):
    def test_shared_browser_and_import_vectors(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures/graphic_reference_tokens.json').read_text(encoding='utf-8'))
        mapping = {fixture['source_id']: fixture['destination_id']}
        for case in fixture['cases']:
            with self.subTest(case=case['name']):
                rewritten = graphics.remap_reference_text(case['text'], mapping)
                self.assertEqual(rewritten, case['expected'])
                self.assertEqual(rewritten.count('$' + fixture['destination_id']), case['count'])
                self.assertEqual(graphics.remap_reference_text(case['text'], {}), case['text'])
        self.assertIsNone(graphics.remap_reference_text(None, mapping))
        self.assertEqual(graphics.remap_reference_text('', mapping), '')


if __name__=='__main__':
    unittest.main()
