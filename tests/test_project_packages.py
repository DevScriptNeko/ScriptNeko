"""Complete portable packages against disposable V41+ fixtures, never user data."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import stat
import tempfile
import unittest
import zipfile

from PIL import Image

from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.package_people import export_person, portable_poll_votes
from scriptneko.project_packages import PackageEngine, PackageError, PackageLimits
from scriptneko.project_packages.archive import FORMAT_VERSION, json_bytes, strict_json


RECIPE = dict(schema_version=2, name='fixture', description='Synthetic package fixture',
              file_extension='.json', template_type='json',
              config={'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/text'}]}})
CHARACTER = dict(id='a' * 32, name='Alice', gender='F', desc='Narrator', aliases=['A'],
                 speakers=['alice'], external_refs=[dict(namespace='vndb', id='c1')])


def tiny_png(color):
    output = BytesIO()
    Image.new('RGB', (2, 2), color).save(output, format='PNG')
    return output.getvalue()


COVER_BYTES = tiny_png('red')
PORTRAIT_BYTES = tiny_png('blue')


def historical_sections(values, schema_version):
    """Build a historical inventory without sections introduced afterwards.

    Individual fixtures still supply the historical rows and metadata for the
    boundary they exercise. Current exports cannot simply be relabelled older.
    """
    from scriptneko.project_packages.schema import SECTIONS
    manifest = json.loads(values['manifest.json'])
    manifest['source']['schema_version'] = schema_version
    for spec in SECTIONS:
        if spec.introduced_version <= schema_version:
            continue
        descriptor = manifest['sections'].pop(spec.table, None)
        if descriptor is not None:
            path = descriptor['path']
            manifest['files'].pop(path)
            manifest['counts'].pop(spec.table)
            values.pop(path)
    values['manifest.json'] = json_bytes(manifest)
EDITOR_IMAGE_BYTES = tiny_png('green')


class ProjectPackagesTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.database = self.root / 'source.sqlite'
        migrate(self.database)
        self.conn = connect(self.database)
        self.addCleanup(self.conn.close)
        self.project = 'source-project'
        self.folder = self.root / 'Source'
        self.folder.mkdir()
        (self.folder / 'a.json').write_bytes(b'{"entries":[]}\n')
        (self.folder / 'output').mkdir()
        (self.folder / 'output/a.json').write_bytes(b'{"entries":["output"]}\n')
        (self.folder / 'assets').mkdir()
        (self.folder / 'assets/game.bin').write_bytes(b'game\x00\xff')
        (self.folder / 'prompt.txt').write_text('Old adopted sidecar')
        (self.folder / '.scriptneko-package-owner.json').write_text('internal-marker-secret')
        self.metadata = dict(folder='Source', name='Synthetic', status='paused', templates=['fixture'],
            engine='missing-provider', source_locale='ja', target_locale='pl', prompt_mode='default',
            guest_password_hash='private-password-hash', _guest_link={'token_hash': 'private-guest-token'},
            allow_guest_edit=True, unknown='private-unknown-setting', info_text='Notes\n日本語',
            _configuration=dict(version=3, prompt='', characters=[deepcopy(CHARACTER)], story_context='Story'),
            _glossaries=dict(version=2, pairs={
                'ja:pl': dict(terms=[dict(id='term01', term='名前', translation='', notes='')], conflicts=[dict(term='名前', previous='Old', selected='')]),
                'en:de': dict(terms=[dict(id='term02', term='Name', translation='Name', notes='Other locale')], conflicts=[])}))
        self.conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                          (self.project, 'Source', 'source', json.dumps(self.metadata)))
        self.conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (1,'Synthetic Alice','do-not-export-password','admin')")
        self.conn.execute("INSERT INTO translator_users(id,username,password_hash) VALUES (2,'Synthetic Bob','do-not-export-password-bob')")
        self.conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('doc',?,'a.json')", (self.project,))
        for identity, target, status, locked in ((10, None, 'untranslated', 0), (11, '', 'translated', 1), (12, 'Text', 'proofread', 0)):
            self.conn.execute('''INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text,target_text,speaker,unit_order,last_edited_by,is_locked,lock_note,entry_status,revision)
                VALUES (?,'doc',?,'日本語',?,'alice',?,1,?,'Lock note',?,7)''', (identity, 'u' + str(identity), target, identity, locked, status))
        self.conn.commit()
        self.engine = PackageEngine()

    def seed_complete(self):
        c = self.conn
        c.execute("INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text,revision,changes,old_source_text,new_source_text) VALUES (10,1,NULL,'',7,?,'Old source','New source')", (json.dumps({'target_text': '', 'source_text': 'New source'}),))
        c.execute("INSERT INTO translator_edit_history(document_id,unit_id,user_id,old_text,new_text) VALUES ('doc','u10',2,'','Review new')")
        c.execute("INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',10,1,'Editor comment')")
        c.execute("INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review','doc','u10',2,'Review comment')")
        c.execute("INSERT INTO translator_editor_file_status(document_id,status,updated_by,pipeline_status) VALUES ('doc','complete',1,'proofread')")
        c.execute("INSERT INTO document_workflow_revisions(document_id,revision) VALUES ('doc',9)")
        c.execute("INSERT INTO translator_file_assignments(document_id,user_id,assigned_by) VALUES ('doc',2,1)")
        group = c.execute("INSERT INTO translator_editor_file_groups(project_id,group_name,sort_order,revision) VALUES (?,'Group',3,8)", (self.project,)).lastrowid
        c.executemany("INSERT INTO translator_editor_file_group_members(group_id,position,document_id) VALUES (?,?,'doc')", [(group, 0), (group, 1)])
        c.execute("INSERT INTO translator_glossary(project_folder,term,translation,notes,created_by,source_locale,target_locale) VALUES ('Source','Legacy','',NULL,1,'ja','pl')")
        c.execute("INSERT INTO translator_translation_memory(project_id,source_text,target_text,usage_count,created_by,source_locale,target_locale) VALUES (?,'日本語','Polski',17,2,'ja','pl')", (self.project,))
        baseline = dict(recipe_name='fixture', choices={'u10': 'keep'}, units=[dict(key='u10', source='日本語', target=None, speaker='alice', gender='F', order=0)], revisions={'10': 7, '11': 7})
        c.execute("INSERT INTO document_baselines VALUES ('doc',?,?,?,?)", (sha256((self.folder / 'a.json').read_bytes()).hexdigest(), sha256((self.folder / 'output/a.json').read_bytes()).hexdigest(), 'f' * 64, json.dumps(baseline)))
        c.execute("INSERT INTO translation_baselines VALUES (?,'a.json',?)", (self.project, json.dumps({'sources': {'u10': '日本語'}, 'targets': {'u10': None}})))
        snapshot = dict(version=1, project_id=self.project, folder='Source', document_id='doc', entry_id=10, file_key='a.json', unit_id='u10')
        task = c.execute('''INSERT INTO translator_tasks(project_id,title,body,assigned_to,created_by,document_id,entry_id,context_snapshot,priority,due_date,labels,progress,checklist,kind)
            VALUES (?,'Poll Source 10','Body',2,1,'doc',10,?,'urgent','2026-12-01','["label"]',25,?,'poll')''',
            (self.project, json.dumps(snapshot), json.dumps([dict(id='checklist00000001', text='Check', done=False)]))).lastrowid
        c.execute("INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,2,'Reply')", (task,))
        c.execute("INSERT INTO task_activity(task_id,user_id,username,action,revision,changes) VALUES (?,1,'Original Alice','updated',2,?)", (task, json.dumps({'title': dict(before='Old', after='Poll Source 10')})))
        raw = b'task\x00attachment'
        c.execute("INSERT INTO task_attachments(task_id,user_id,filename,size,sha256,content) VALUES (?,1,'task.bin',?,?,?)", (task, len(raw), sha256(raw).hexdigest(), raw))
        c.execute('INSERT INTO task_polls(task_id,closed) VALUES (?,1)', (task,))
        option = c.execute("INSERT INTO task_poll_options(task_id,position,text) VALUES (?,0,'Yes')", (task,)).lastrowid
        c.executemany('INSERT INTO task_poll_votes(task_id,user_id,option_id) VALUES (?,?,?)', [(task, 1, option), (task, 2, option)])
        c.execute("INSERT INTO translator_editor_attachments(entry_id,document_id,filename,user_id) VALUES (10,'doc','image.png',1)")
        attachment = self.folder / 'attachments/10/image.png'
        attachment.parent.mkdir(parents=True)
        attachment.write_bytes(EDITOR_IMAGE_BYTES)
        for table, fields, values in (
            ('project_covers', 'project_id,version,content,mime,digest', (self.project, 4, COVER_BYTES, 'image/png', sha256(COVER_BYTES).hexdigest())),
            ('character_portraits', 'project_id,character_id,version,content,mime,digest', (self.project, CHARACTER['id'], 8, PORTRAIT_BYTES, 'image/png', sha256(PORTRAIT_BYTES).hexdigest()))):
            c.execute('INSERT INTO ' + table + '(' + fields + ') VALUES (' + ','.join('?' for _ in values) + ')', values)
        provenance = {'character:' + CHARACTER['id'] + ':desc': 'Narrator', 'portrait:' + CHARACTER['id']: sha256(PORTRAIT_BYTES).hexdigest(), 'asset_source:portrait:' + CHARACTER['id']: {'url': 'https://example.invalid/portrait', 'sha256': sha256(PORTRAIT_BYTES).hexdigest()}}
        c.execute("INSERT INTO project_enrichment_provenance VALUES (?,'vndb','v1',?,?,1)", (self.project, json.dumps({'namespace': 'vndb', 'id': 'v1', 'title': 'Synthetic'}), json.dumps(provenance)))
        c.execute("INSERT INTO translator_dialogue_files(project_folder,filename,role) VALUES ('Source','a.json','source')")
        dialogue = c.execute("INSERT INTO translator_dialogues(project_folder,dialogue_key,source_content,target_content,last_edited_by) VALUES ('Source','old-dialogue','Old',NULL,1)").lastrowid
        c.execute("INSERT INTO translator_dialogue_history(dialogue_id,user_id,new_content) VALUES (?,2,'Historical')", (dialogue,))
        chat = c.execute("INSERT INTO translator_chat_groups(project_id,name,created_by) VALUES (?,'Project discussion',1)", (self.project,)).lastrowid
        c.execute('INSERT INTO translator_chat_group_members(group_id,user_id) VALUES (?,1)', (chat,))
        c.execute("INSERT INTO translator_chat_group_messages(group_id,from_user_id,body) VALUES (?,2,'Chat text')", (chat,))
        c.execute("INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (2,?,1)", (self.project,))
        c.execute("INSERT INTO translator_user_project_roles(user_id,project_id,role) VALUES (2,?,'editor')", (self.project,))
        c.commit()
        return task, option

    def export(self, **options):
        self.conn.execute('BEGIN')
        try:
            result = self.engine.export(self.conn, self.project, self.root / ('package-' + str(len(list(self.root.glob('*.zip')))) + '.zip'),
                project_root=self.folder, recipes={'fixture': RECIPE}, effective_prompt='Inherited instructions', **options)
        finally:
            self.conn.rollback()
        return self.engine.preview(result.path)

    def destination(self):
        database = self.root / ('destination-' + str(len(list(self.root.glob('destination-*')))) + '.sqlite')
        migrate(database)
        conn = connect(database)
        self.addCleanup(conn.close)
        conn.execute("INSERT INTO translator_users(id,username,password_hash,role) VALUES (99,'Destination admin','local-password','admin')")
        conn.commit()
        conn.execute('BEGIN IMMEDIATE')
        return conn

    def test_complete_round_trip_preserves_content_without_accounts_permissions_or_live_jobs(self):
        task, _ = self.seed_complete()
        package = self.export(include_chat=True)
        raw = b''.join(zipfile.ZipFile(package.path).read(name) for name in zipfile.ZipFile(package.path).namelist())
        for secret in (b'private-password-hash', b'private-guest-token', b'private-unknown-setting', b'do-not-export-password', b'internal-marker-secret'):
            self.assertNotIn(secret, raw)
        self.assertEqual(package.metadata['_configuration']['prompt'], 'Inherited instructions')
        self.assertEqual(len(package.metadata['_glossaries']['pairs']), 2)
        target = self.destination()
        imported = self.engine.apply(target, package, project_id='clone', folder='Clone')
        staged = self.engine.stage(package, self.root / 'staged', imported.id_maps)
        self.assertEqual((staged.project / 'output/a.json').read_bytes(), (self.folder / 'output/a.json').read_bytes())
        self.assertEqual((staged.attachments / str(imported.id_maps['translator_editor_entries'][10]) / 'image.png').read_bytes(), EDITOR_IMAGE_BYTES)
        rows = [dict(row) for row in target.execute('SELECT * FROM translator_editor_entries ORDER BY id')]
        self.assertEqual([row['target_text'] for row in rows], [None, '', 'Text'])
        self.assertEqual([row['entry_status'] for row in rows], ['untranslated', 'translated', 'proofread'])
        self.assertEqual([row['revision'] for row in rows], [7, 7, 7])
        self.assertEqual(target.execute('SELECT COUNT(*) FROM translator_comments').fetchone()[0], 2)
        self.assertEqual(target.execute('SELECT COUNT(*) FROM translator_editor_file_group_members').fetchone()[0], 2)
        self.assertEqual(target.execute('SELECT content FROM task_attachments').fetchone()[0], b'task\x00attachment')
        self.assertEqual(target.execute('SELECT content FROM project_covers').fetchone()[0], COVER_BYTES)
        self.assertEqual(target.execute('SELECT content FROM character_portraits').fetchone()[0], PORTRAIT_BYTES)
        clone_task = dict(target.execute('SELECT * FROM translator_tasks').fetchone())
        snapshot = json.loads(clone_task['context_snapshot'])
        self.assertEqual(snapshot['project_id'], 'clone')
        self.assertEqual(snapshot['entry_id'], imported.id_maps['translator_editor_entries'][10])
        self.assertEqual(clone_task['title'], 'Poll Source 10')
        self.assertEqual(len(portable_poll_votes(target, [imported.id_maps['translator_tasks'][task]])), 2)
        self.assertEqual(export_person(target, 'translator_editor_entries', rows[0]['id'], 'last_edited_by')['label'], 'Synthetic Alice')
        for table in ('translator_project_access', 'translator_user_project_roles', 'translator_chat_group_members', 'translation_jobs', 'task_reads', 'edit_operations', 'translator_editor_notifications'):
            self.assertEqual(target.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 0, table)
        self.assertEqual(target.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 1)
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])
        target.commit()
        target.execute('BEGIN')
        second = self.engine.export(target, 'clone', self.root / 'second.zip', project_root=staged.project,
                                    recipes={'fixture': RECIPE}, include_chat=True)
        target.rollback()
        reexported = self.engine.preview(second.path)
        self.assertEqual(len(reexported.sections['task_poll_votes']), 2)
        self.assertEqual(reexported.sections['translator_editor_entries'][0]['target_text'], None)
        self.assertEqual(len(reexported.participants), 2)

    def test_chat_is_opt_in_and_explicit_mapping_preserves_attribution(self):
        self.seed_complete()
        package = self.export()
        self.assertNotIn('translator_chat_groups', package.sections)
        target = self.destination()
        imported = self.engine.apply(target, package, project_id='mapped', folder='Mapped', actor_map={'user:1': 99})
        entry = target.execute('SELECT id,last_edited_by FROM translator_editor_entries ORDER BY id').fetchone()
        self.assertEqual(entry['last_edited_by'], 99)
        self.assertEqual(export_person(target, 'translator_editor_entries', entry['id'], 'last_edited_by')['label'], 'Synthetic Alice')
        self.assertTrue(imported.participants)

    def rewrite(self, package, changes=None, extra=()):
        destination = self.root / ('bad-' + str(len(list(self.root.glob('bad-*')))) + '.zip')
        with zipfile.ZipFile(package.path) as source, zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED) as target:
            values = {name: source.read(name) for name in source.namelist()}
            if changes:
                changes(values)
            for name, raw in values.items():
                target.writestr(name, raw)
            for name, raw in extra:
                target.writestr(name, raw)
        return destination

    def change_data(self, values, path, raw):
        values[path] = raw
        manifest = json.loads(values['manifest.json'])
        manifest['files'][path].update(size=len(raw), sha256=sha256(raw).hexdigest())
        values['manifest.json'] = json_bytes(manifest)

    def seed_post_media(self):
        task, _ = self.seed_complete()
        comment = self.conn.execute('SELECT id FROM translator_task_comments WHERE task_id=?', (task,)).fetchone()[0]
        output = BytesIO()
        frames = [Image.new('RGB', (500, 200), color) for color in ('red', 'blue')]
        frames[0].save(output, 'GIF', save_all=True, append_images=frames[1:], duration=120, loop=0)
        animation = output.getvalue()
        for parent, name, raw, mime in ((None, 'scene.png', COVER_BYTES, 'image/png'),
                                      (comment, 'wave.gif', animation, 'image/gif')):
            self.conn.execute('''INSERT INTO task_attachments(task_id,comment_id,user_id,filename,size,sha256,content,media_type)
                VALUES (?,?,2,?,?,?,?,?)''', (task, parent, name, len(raw), sha256(raw).hexdigest(), raw, mime))
        for parent, actor, emoji in ((None, 1, '👍'), (None, 2, '👍'), (comment, 2, '❤️')):
            self.conn.execute('''INSERT INTO task_post_reactions(task_id,comment_id,user_id,username,reaction)
                SELECT ?,?,id,username,? FROM translator_users WHERE id=?''', (task, parent, emoji, actor))
        self.conn.commit()
        return task, comment, animation

    def test_post_media_and_reactions_roundtrip_preserves_ownership_bytes_and_people(self):
        from scriptneko.adapters.persistence.tasks import TasksRepository
        task, comment, animation = self.seed_post_media()
        package = self.export()
        self.assertEqual(package.summary()['version'], FORMAT_VERSION)
        self.assertEqual(self.engine.preview(package.path).digest, package.digest)
        target = self.destination()
        # Deliberate many-to-one mapping must not collapse historical people.
        imported = self.engine.apply(target, package, project_id='media-clone', folder='MediaClone',
                                     actor_map={row['id']: 99 for row in package.participants})
        mapped_task = imported.id_maps['translator_tasks'][task]
        mapped_comment = imported.id_maps['translator_task_comments'][comment]
        owned = [dict(row) for row in target.execute('SELECT * FROM task_attachments')]
        self.assertEqual(next(row for row in owned if row['filename'] == 'wave.gif')['comment_id'], mapped_comment)
        self.assertEqual(next(row for row in owned if row['filename'] == 'wave.gif')['content'], animation)
        self.assertEqual(next(row for row in owned if row['filename'] == 'scene.png')['media_type'], 'image/png')
        self.assertIsNone(next(row for row in owned if row['filename'] == 'task.bin')['media_type'])
        repo = TasksRepository(target)
        root = repo.reactions(mapped_task, None, 99)
        self.assertEqual(root[0]['count'], 2)
        self.assertTrue(root[0]['mine'])
        self.assertEqual({row['username'] for row in root[0]['users']}, {'Synthetic Alice', 'Synthetic Bob'})
        self.assertEqual(repo.reactions(mapped_task, mapped_comment, 99)[0]['reaction'], '❤️')
        self.assertEqual({row[0] for row in target.execute('SELECT origin FROM task_post_reactions')}, {'historical'})
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])
        staged = self.engine.stage(package, self.root / 'post-media-stage', imported.id_maps)
        target.commit()
        target.execute('BEGIN')
        second = self.engine.export(target, 'media-clone', self.root / 'post-media-second.zip',
                                    project_root=staged.project, recipes={'fixture': RECIPE})
        target.rollback()
        again = self.engine.preview(second.path)
        self.assertEqual(len(again.sections['task_post_reactions']), 3)
        self.assertEqual(len(again.sections['task_attachments']), 3)
        self.assertEqual({row['label'] for row in again.participants}, {'Synthetic Alice', 'Synthetic Bob'})
        # Only an explicit new reaction replaces the mapped historical reactions.
        repo.react(mapped_task, None, 99, '🎉')
        changed = repo.reactions(mapped_task, None, 99)
        self.assertEqual([(row['reaction'], row['count']) for row in changed], [('🎉', 1)])
        self.assertEqual(len(repo.reactions(mapped_task, mapped_comment, 99)), 1)

    def test_post_package_rejects_cross_task_reply_and_unrecognized_media_or_reaction(self):
        task, comment, _ = self.seed_post_media()
        snapshot = json.dumps(dict(version=1, project_id=self.project, folder='Source', document_id=None,
                                   entry_id=None, file_key=None, unit_id=None))
        other = self.conn.execute("INSERT INTO translator_tasks(project_id,title,context_snapshot) VALUES (?,'Other',?)", (self.project, snapshot)).lastrowid
        self.conn.commit()
        package = self.export()
        for table, field, value in (('task_attachments', 'task_id', other),
                                    ('task_post_reactions', 'task_id', other),
                                    ('task_attachments', 'media_type', 'image/svg+xml'),
                                    ('task_attachments', 'filename', 'hidden.html'),
                                    ('task_post_reactions', 'reaction', 'custom')):
            rows = deepcopy(package.sections[table])
            row = next(row for row in rows if row['comment_id'] == comment)
            row[field] = value
            raw = b''.join(json_bytes(row) + b'\n' for row in rows)
            path = self.rewrite(package, lambda values: self.change_data(values, 'data/' + table + '.jsonl', raw))
            with self.subTest(table=table, field=field), self.assertRaises(PackageError):
                self.engine.preview(path)
        path = self.rewrite(package, lambda values: values.__setitem__('manifest.json',
            json_bytes(json.loads(values['manifest.json']) | {'version': 1})))
        with self.assertRaises(PackageError):
            self.engine.preview(path)

    def test_task_image_import_validates_actual_pixels_before_publication(self):
        task, _, _ = self.seed_post_media()
        # Source bytes with a forged declaration pass ZIP/hash checks, not decoding.
        raw = b'GIF89a' + b'not valid image frames'
        self.conn.execute('''UPDATE task_attachments SET content=?,size=?,sha256=? WHERE task_id=? AND filename='wave.gif' ''',
                          (raw, len(raw), sha256(raw).hexdigest(), task))
        self.conn.commit()
        with self.assertRaises(PackageError):
            self.export()

    def test_strict_json_checksums_manifest_allowlist_and_foreign_relations(self):
        package = self.export()
        for mutate in (
            lambda values: values.__setitem__('data/project.json', b'{}'),
            lambda values: self.change_data(values, 'data/project.json', b'{"folder":"Source","folder":"Source"}'),
            lambda values: self.change_data(values, 'data/project.json', b'{"value":NaN}'),
            lambda values: self.change_data(values, 'data/translator_editor_entries.jsonl', json_bytes(package.sections['translator_editor_entries'][0] | {'document_id': 'foreign'})),
            lambda values: values.__setitem__('manifest.json', json_bytes(json.loads(values['manifest.json']) | {'secret': 'forbidden'})),
        ):
            with self.subTest(mutate=mutate), self.assertRaises(PackageError):
                self.engine.preview(self.rewrite(package, mutate))
        with self.assertRaises(PackageError):
            self.engine.preview(self.rewrite(package, extra=[('undeclared.json', b'{}')]))

    def test_archive_paths_links_case_conflicts_and_symmetric_limits(self):
        package = self.export()
        for name in ('../outside', '/absolute', 'C:/absolute', 'project/NUL', 'project/a.json', 'project/A.json', 'project/a.json/child', 'project/x:stream', 'project/trailing. ', 'project/back\\slash'):
            with self.subTest(name=name), self.assertRaises(PackageError):
                self.engine.preview(self.rewrite(package, extra=[(name, b'x')]))
        path = self.root / 'link.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            info = zipfile.ZipInfo('link')
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, 'target')
        with self.assertRaises(PackageError):
            self.engine.preview(path)
        for limits in (PackageLimits(max_files=2), PackageLimits(max_bytes=16), PackageLimits(max_compressed_bytes=16), PackageLimits(max_rows=2), PackageLimits(max_json_line_bytes=4)):
            engine = PackageEngine(limits=limits)
            with self.subTest(limits=limits), self.assertRaises(PackageError):
                engine.preview(package.path)
            self.conn.execute('BEGIN')
            try:
                with self.assertRaises(PackageError):
                    engine.export(self.conn, self.project, self.root / 'oversized.zip', project_root=self.folder, recipes={'fixture': RECIPE}, effective_prompt='Instructions')
            finally:
                self.conn.rollback()

    def test_missing_sources_attachments_recipes_and_changed_preview_fail_closed(self):
        self.seed_complete()
        source = self.folder / 'a.json'
        source.rename(self.folder / 'a.missing')
        with self.assertRaises(PackageError):
            self.export()
        (self.folder / 'a.missing').rename(source)
        attachment = self.folder / 'attachments/10/image.png'
        attachment.unlink()
        with self.assertRaises(PackageError):
            self.export()
        attachment.write_bytes(EDITOR_IMAGE_BYTES)
        self.conn.execute('BEGIN')
        try:
            with self.assertRaises(PackageError):
                self.engine.export(self.conn, self.project, self.root / 'missing-recipe.zip', project_root=self.folder,
                                   recipes={}, effective_prompt='Instructions')
        finally:
            self.conn.rollback()
        package = self.export()
        package.path.write_bytes(b'changed')
        target = self.destination()
        with self.assertRaises(PackageError):
            self.engine.apply(target, package, project_id='clone', folder='Clone')
        self.assertEqual(target.execute('SELECT COUNT(*) FROM projects').fetchone()[0], 0)

    def test_extension_context_composes_two_clones_without_replacing_user_text(self):
        extension = dict(plugin_id='synthetic', plugin_version='1.0.0', data_version=1,
                         data=dict(project_id=self.project, entry_id=10, text='Source 10'))
        package = self.export(extensions=[extension])
        target = self.destination()
        imported = self.engine.apply(target, package, project_id='first', folder='First')
        staged = self.engine.stage(package, self.root / 'extension-stage', imported.id_maps)
        context = imported.extension_contexts['synthetic']
        self.assertEqual(dict(context['entry_ids'])[10], imported.id_maps['translator_editor_entries'][10])
        target.commit()
        target.execute('BEGIN')
        second = self.engine.export(target, 'first', self.root / 'extension-second.zip', project_root=staged.project,
            recipes={'fixture': RECIPE}, extensions=[extension], extension_contexts=[context])
        target.rollback()
        destination = self.destination()
        clone = self.engine.apply(destination, self.engine.preview(second.path), project_id='second', folder='Second')
        self.assertEqual(clone.extension_contexts['synthetic']['source_project_id'], self.project)
        self.assertEqual(dict(clone.extension_contexts['synthetic']['entry_ids'])[10], clone.id_maps['translator_editor_entries'][dict(context['entry_ids'])[10]])
        self.assertEqual(self.engine.preview(second.path).extensions[0]['data']['text'], 'Source 10')

    def test_recipe_alias_keeps_baseline_decisions_hashes_and_original_provenance(self):
        self.seed_complete()
        recipe_hash = sha256(json.dumps(RECIPE, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.conn.execute("UPDATE document_baselines SET recipe_hash=?", (recipe_hash,))
        self.conn.commit()
        package = self.export()
        target = self.destination()
        imported = self.engine.apply(target, package, project_id='alias', folder='Alias', recipe_map={'fixture': 'fixture-imported'})
        baseline = dict(target.execute('SELECT * FROM document_baselines').fetchone())
        snapshot = json.loads(baseline['snapshot'])
        self.assertEqual(snapshot['recipe_name'], 'fixture-imported')
        self.assertEqual(snapshot['package_source_recipe'], dict(name='fixture', sha256=recipe_hash))
        self.assertEqual(snapshot['choices'], {'u10': 'keep'})
        self.assertEqual(snapshot['revisions'], {str(imported.id_maps['translator_editor_entries'][10]): 7, str(imported.id_maps['translator_editor_entries'][11]): 7})
        self.assertEqual(baseline['recipe_hash'], sha256(json.dumps(RECIPE | {'name': 'fixture-imported'}, sort_keys=True, ensure_ascii=False).encode()).hexdigest())
        self.assertEqual(baseline['source_hash'], package.sections['document_baselines'][0]['source_hash'])
        staged = self.engine.stage(package, self.root / 'alias-stage', imported.id_maps)
        target.commit()
        target.execute('BEGIN')
        second = self.engine.export(target, 'alias', self.root / 'alias-second.zip', project_root=staged.project,
                                    recipes={'fixture-imported': RECIPE | {'name': 'fixture-imported'}})
        target.rollback()
        self.assertEqual(self.engine.preview(second.path).sections['document_baselines'][0]['snapshot']['package_source_recipe']['sha256'], recipe_hash)

    def test_detached_historical_context_and_activity_ids_are_remapped_without_live_rows(self):
        self.seed_complete()
        snapshot = dict(version=1, project_id=self.project, folder='Source', document_id='missing-doc', entry_id=9999, file_key='deleted.json', unit_id='deleted-unit')
        self.conn.execute("INSERT INTO translator_tasks(project_id,title,context_snapshot) VALUES (?,'Detached',?)", (self.project, json.dumps(snapshot)))
        changes = dict(comment_id={'after': 9998}, attachment={'before': dict(id=9997, filename='removed.bin', size=10)}, assigned_to={'before': 1, 'after': 2})
        self.conn.execute("UPDATE task_activity SET changes=?", (json.dumps(changes),))
        self.conn.commit()
        package = self.export()
        target = self.destination()
        imported = self.engine.apply(target, package, project_id='detached', folder='Detached')
        task = target.execute("SELECT document_id,entry_id,context_snapshot FROM translator_tasks WHERE title='Detached'").fetchone()
        value = json.loads(task['context_snapshot'])
        self.assertIsNone(task['document_id'])
        self.assertIsNone(task['entry_id'])
        self.assertNotEqual(value['document_id'], 'missing-doc')
        self.assertNotEqual(value['entry_id'], 9999)
        self.assertIsNone(target.execute('SELECT 1 FROM translator_editor_entries WHERE id=?', (value['entry_id'],)).fetchone())
        later = target.execute("INSERT INTO translator_editor_entries(document_id,unit_id) VALUES (?,'later')", (imported.id_maps['documents']['doc'],)).lastrowid
        self.assertGreater(later, value['entry_id'])
        activity = json.loads(target.execute('SELECT changes FROM task_activity').fetchone()[0])
        self.assertEqual(activity['comment_id']['after'], imported.id_maps['translator_task_comments'][9998])
        self.assertEqual(activity['attachment']['before']['id'], imported.id_maps['task_attachments'][9997])
        self.assertTrue(activity['assigned_to']['before']['participant'].startswith('person:'))
        self.assertEqual(activity['assigned_to']['before']['label'], 'Synthetic Alice')
        staged = self.engine.stage(package, self.root / 'detached-stage', imported.id_maps)
        target.commit()
        target.execute('BEGIN')
        second = self.engine.export(target, 'detached', self.root / 'detached-second.zip', project_root=staged.project, recipes={'fixture': RECIPE})
        target.rollback()
        self.assertEqual(len(self.engine.preview(second.path).participants), 2)

    def test_optional_ai_history_is_inert_secret_free_and_roundtrips_its_participant(self):
        self.conn.execute("INSERT INTO translator_users(id,username,password_hash) VALUES (3,'Historical AI actor','another-private-password')")
        for identity, state, actor in (('terminal', 'completed', 3), ('active', 'queued', 1)):
            self.conn.execute('''INSERT INTO translation_jobs(id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,document_id,source_context,state,created_at,updated_at)
                VALUES (?,'Source','a.json',?,?,'synthetic','hash',?,'doc','{"version":1,"document_id":"doc"}',?,1,2)''',
                (identity, self.project, actor, json.dumps({'api_key': 'private-provider-key', 'prompt': 'private-provider-request',
                    'settings': {'model': 'synthetic-model', 'api_key': 'private-settings-key'}}), state))
        request = dict(system='Instructions mention api_key as source text', user='u10::SPEAKER_FEMALE::Literal sent source',
            source_locale='ja', target_locale='pl', timeout=120, surface='translator', project_id=self.project,
            batch_id='private-batch-id', actor_id=3, headers={'Authorization': 'private-transport-secret'})
        snapshot = dict(request=request, units=[['u10', 'F', 'Original source', 'alice']],
            rows=[dict(unit_id='u10', speaker='alice', character_name='Frozen Alice', source='Literal sent source',
                api_key='private-row-secret')], entries=[{'api_key': 'private-entry-secret'}])
        self.conn.execute("INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count,result) VALUES ('batch','terminal',0,?,'applied','private-job-receipt',1,?)",
                          (json.dumps(snapshot), json.dumps({'u10': 'Translated target'})))
        self.conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at,finished_at,response_text,response_tokens) VALUES ('attempt','batch',1,'received',1,2,'Translated response',12)")
        self.conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at,finished_at,response_text,response_tokens) VALUES ('retry','batch',2,'received',3,4,'Retry response',13)")
        self.conn.commit()
        self.assertEqual(self.export().ai_history, [])
        package = self.export(include_ai_history=True)
        self.assertEqual(len(package.ai_history), 1)
        self.assertEqual(package.ai_history[0]['participant'], 'user:3')
        attempt = package.ai_history[0]['attempts'][0]
        self.assertEqual(attempt['batch_number'], 1)
        self.assertEqual(attempt['sent'], {key: request[key] for key in ('system', 'user', 'source_locale', 'target_locale', 'timeout', 'surface')} | {'model': 'synthetic-model'})
        self.assertEqual(attempt['response_text'], 'Translated response')
        self.assertEqual(attempt['rows'], [dict(unit_id='u10', speaker='alice', character_name='Frozen Alice', source='Literal sent source', target=None)])
        retry = package.ai_history[0]['attempts'][1]
        self.assertEqual(retry['rows'], [dict(unit_id='u10', speaker='alice', character_name='Frozen Alice', source='Literal sent source', target='Translated target')])
        self.assertEqual(retry['response_text'], 'Retry response')
        for secret in ('private-provider-key', 'private-provider-request', 'private-settings-key', 'private-transport-secret',
                       'private-row-secret', 'private-entry-secret', 'private-job-receipt', 'private-batch-id'):
            self.assertNotIn(secret, json.dumps(package.ai_history))
        for section, extra in (('sent', {'settings': {'api_key': 'injected-secret'}}), ('rows', {'credentials': 'injected-secret'})):
            changed = deepcopy(package.ai_history[0])
            evidence = changed['attempts'][0][section]
            if section == 'rows':
                evidence = evidence[0]
            evidence.update(extra)
            path = self.rewrite(package, lambda values: self.change_data(values, 'data/ai-history.jsonl', json_bytes(changed) + b'\n'))
            with self.subTest(section=section), self.assertRaises(PackageError):
                self.engine.preview(path)
        target = self.destination()
        imported = self.engine.apply(target, package, project_id='history', folder='History')
        self.assertEqual(target.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0], 0)
        self.assertEqual(target.execute('SELECT COUNT(*) FROM package_ai_history').fetchone()[0], 1)
        staged = self.engine.stage(package, self.root / 'history-stage', imported.id_maps)
        target.commit()
        target.execute('BEGIN')
        second = self.engine.export(target, 'history', self.root / 'history-second.zip', project_root=staged.project,
                                    recipes={'fixture': RECIPE}, include_ai_history=True)
        target.rollback()
        reexported = self.engine.preview(second.path)
        self.assertEqual(len(reexported.ai_history), 1)
        self.assertEqual(reexported.ai_history[0]['attempts'], package.ai_history[0]['attempts'])
        self.assertEqual(next(row for row in reexported.participants if row['id'] == reexported.ai_history[0]['participant'])['label'], 'Historical AI actor')

    def test_old_and_compacted_ai_evidence_and_nullable_actor_remain_inert(self):
        self.conn.execute('''INSERT INTO translation_jobs(id,folder,file_key,project_id,actor_id,provider,source_hash,snapshot,document_id,source_context,state,created_at,updated_at)
            VALUES ('history-old','Source','a.json',?,1,'synthetic','hash','{}','doc','{"version":1,"document_id":"doc"}','failed',1,2)''', (self.project,))
        request = dict(system='Old system', user='u10::NEUTRAL_CONTEXT::Old literal source', source_locale='ja', target_locale='pl', timeout=120)
        for index, snapshot in enumerate((dict(request=request, units=[['u10', 'N', 'Original source', None]]), {'compacted_at': 3})):
            self.conn.execute("INSERT INTO translation_batches(id,job_id,position,snapshot,state,operation_id,unit_count) VALUES (?,'history-old',?,?,'pending',?,1)",
                ('old-batch-' + str(index), index, json.dumps(snapshot), 'local-receipt-' + str(index)))
            self.conn.execute("INSERT INTO translation_attempts(id,batch_id,number,state,started_at,error_code) VALUES (?,?,1,'failed',1,'provider')",
                ('old-attempt-' + str(index), 'old-batch-' + str(index)))
        self.conn.commit()
        package = self.export(include_ai_history=True)
        attempts = package.ai_history[0]['attempts']
        self.assertEqual(attempts[0]['rows'], [dict(unit_id='u10', speaker=None, character_name=None, source='Old literal source', target=None)])
        self.assertEqual(attempts[0]['sent']['surface'], 'translator')
        self.assertIsNone(attempts[1]['rows'])
        self.assertIsNone(attempts[1]['sent'])
        target = self.destination()
        imported = self.engine.apply(target, package, project_id='unknown-actor', folder='UnknownActor')
        payload = json.loads(target.execute('SELECT payload FROM package_ai_history').fetchone()[0])
        payload['participant'] = None
        target.execute('UPDATE package_ai_history SET payload=?', (json.dumps(payload),))
        staged = self.engine.stage(package, self.root / 'old-history-stage', imported.id_maps)
        target.commit()
        target.execute('BEGIN')
        exported = self.engine.export(target, 'unknown-actor', self.root / 'old-history.zip', project_root=staged.project, recipes={'fixture': RECIPE}, include_ai_history=True)
        target.rollback()
        retained = self.engine.preview(exported.path)
        self.assertIsNone(retained.ai_history[0]['participant'])
        final = self.destination()
        self.engine.apply(final, retained, project_id='unknown-actor-again', folder='UnknownActorAgain')
        self.assertIsNone(json.loads(final.execute('SELECT payload FROM package_ai_history').fetchone()[0])['participant'])
        self.assertEqual(final.execute('SELECT COUNT(*) FROM translation_jobs').fetchone()[0], 0)

    def test_public_preview_is_small_and_contains_review_counts(self):
        self.seed_complete()
        summary = self.export().summary()
        self.assertEqual(summary['character_count'], 1)
        self.assertEqual(summary['glossary_counts'], {'ja:pl': dict(terms=1, conflicts=1), 'en:de': dict(terms=1, conflicts=0)})
        self.assertNotIn('_configuration', summary['project'])
        self.assertNotIn('_glossaries', summary['project'])
        self.assertEqual(set(summary['recipes'][0]), {'name', 'template_type', 'file_extension', 'schema_version'})
        self.assertEqual(set(summary['participants'][0]), {'id', 'label'})

    def test_capture_rejects_changing_external_recipes(self):
        calls = []
        def recipe_snapshot():
            calls.append(True)
            return {'fixture': RECIPE if len(calls) == 1 else RECIPE | {'description': 'Changed'}}
        self.conn.execute('BEGIN')
        try:
            with self.assertRaises(PackageError) as caught:
                self.engine.capture(self.conn, self.project, self.root / 'changing-snapshot', project_root=self.folder,
                                    recipes=recipe_snapshot, effective_prompt='Instructions')
            self.assertEqual(caught.exception.code, 'conflict')
        finally:
            self.conn.rollback()

    def test_44000_entry_counts_statuses_null_empty_and_statistics_survive(self):
        self.conn.execute('DELETE FROM translator_editor_entries')
        rows = [('doc', str(index), '日本語', None if index % 3 == 0 else '' if index % 3 == 1 else 'Polski', index, index % 2, 'translated' if index % 3 else 'untranslated') for index in range(44000)]
        self.conn.executemany('INSERT INTO translator_editor_entries(document_id,unit_id,source_text,target_text,unit_order,is_locked,entry_status) VALUES (?,?,?,?,?,?,?)', rows)
        self.conn.commit()
        package = self.export()
        self.assertEqual(len(package.sections['translator_editor_entries']), 44000)
        target = self.destination()
        self.engine.apply(target, package, project_id='large', folder='Large')
        statistics = 'SELECT COUNT(*),SUM(target_text IS NULL),SUM(target_text=\'\'),SUM(is_locked),SUM(entry_status=\'translated\'),SUM(length(source_text)) FROM translator_editor_entries'
        self.assertEqual(tuple(target.execute(statistics).fetchone()), tuple(self.conn.execute(statistics).fetchone()))
        self.assertEqual(list(target.execute('PRAGMA foreign_key_check')), [])


if __name__ == '__main__':
    unittest.main()
