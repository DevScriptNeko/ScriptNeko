"""Portable tags include author evidence and typed links, without command receipts."""
import json
import unittest
import zipfile

import test_project_packages as fixtures
from scriptneko.adapters.persistence.package_people import export_person
from scriptneko.project_packages import PackageError
from scriptneko.project_packages.archive import json_bytes


class DialogueTagsTransferTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.ProjectPackagesTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.tag_id, self.association_id, self.history_id = 'a' * 32, 'b' * 32, 'c' * 32
        self.f.conn.execute('INSERT INTO dialogue_tags VALUES (?,?,?,?,?,2,1,2,100,102)',
            (self.tag_id, self.f.project, 'Quest Item', 'quest item', '#a78bfa'))
        self.f.conn.execute('INSERT INTO dialogue_tag_states VALUES (10,3)')
        self.f.conn.execute("INSERT INTO dialogue_entry_tags VALUES (?,10,?,1,'mcp',100)",
                            (self.association_id, self.tag_id))
        self.f.conn.execute("INSERT INTO dialogue_tag_history VALUES (?,?, 'doc',10,2,'mcp',3,'[]',?,100)",
                            (self.history_id, self.f.project, json.dumps([self.tag_id])))
        self.f.conn.execute("INSERT INTO dialogue_tag_operations VALUES ('user:1','private-tag-receipt','fingerprint','{}')")
        self.f.conn.commit()

    def target(self, package, mapping=None):
        conn = self.f.destination()
        result = self.f.engine.apply(conn, package, project_id='9' * 32, folder='TagsClone',
                                    actor_map=mapping or {})
        return conn, result

    def mutate(self, package, table, mutation):
        path = 'data/' + table + '.jsonl'
        def change(values):
            rows = [json.loads(line) for line in values[path].splitlines()]
            mutation(rows)
            self.f.change_data(values, path, b''.join(json_bytes(row) for row in rows))
        return self.f.rewrite(package, change)

    def test_complete_graph_remaps_tag_and_entry_ids_and_preserves_provenance(self):
        package = self.f.export()
        conn, result = self.target(package, {'user:1':99, 'user:2':99})
        maps = result.id_maps
        tag = conn.execute('SELECT * FROM dialogue_tags').fetchone()
        association = conn.execute('SELECT * FROM dialogue_entry_tags').fetchone()
        state = conn.execute('SELECT * FROM dialogue_tag_states').fetchone()
        history = conn.execute('SELECT * FROM dialogue_tag_history').fetchone()
        self.assertEqual(tag['id'], maps['dialogue_tags'][self.tag_id])
        self.assertEqual(association['tag_id'], tag['id'])
        self.assertEqual(association['entry_id'], maps['translator_editor_entries'][10])
        self.assertEqual(state['entry_id'], association['entry_id'])
        self.assertEqual(state['revision'], 3)
        self.assertEqual(history['document_id'], maps['documents']['doc'])
        self.assertEqual(json.loads(history['after_tags']), [tag['id']])
        self.assertEqual(export_person(conn, 'dialogue_tags', tag['id'], 'created_by')['label'], 'Synthetic Alice')
        self.assertEqual(export_person(conn, 'dialogue_tags', tag['id'], 'updated_by')['label'], 'Synthetic Bob')
        self.assertEqual(export_person(conn, 'dialogue_entry_tags', association['id'], 'assigned_by')['label'], 'Synthetic Alice')
        self.assertEqual(export_person(conn, 'dialogue_tag_history', history['id'], 'actor_id')['label'], 'Synthetic Bob')
        self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])

    def test_unmapped_authors_preserved_without_inventing_login_accounts(self):
        conn, _ = self.target(self.f.export())
        tag = conn.execute('SELECT * FROM dialogue_tags').fetchone()
        association = conn.execute('SELECT * FROM dialogue_entry_tags').fetchone()
        self.assertIsNone(tag['created_by'])
        self.assertIsNone(association['assigned_by'])
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_users').fetchone()[0], 1)
        self.assertEqual(export_person(conn, 'dialogue_tags', tag['id'], 'created_by')['label'], 'Synthetic Alice')

    def test_receipts_are_not_exported_or_imported(self):
        package = self.f.export()
        with zipfile.ZipFile(package.path) as archive:
            self.assertNotIn('data/dialogue_tag_operations.jsonl', archive.namelist())
            self.assertNotIn(b'private-tag-receipt', b'\n'.join(archive.read(name) for name in archive.namelist() if name.startswith('data/')))
        conn, _ = self.target(package)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM dialogue_tag_operations').fetchone()[0], 0)

    def test_invalid_tag_graph_rejected_before_application(self):
        package = self.f.export()
        for table, mutate in [('dialogue_tags', lambda rows: rows[0].update(name_key='forged')),
                ('dialogue_tags', lambda rows: rows[0].update(color='url(evil)')),
                ('dialogue_entry_tags', lambda rows: rows[0].update(tag_id='f' * 32)),
                ('dialogue_tag_history', lambda rows: rows[0].update(after_tags=['f' * 32])),
                ('dialogue_tag_states', lambda rows: rows[0].update(revision=-1)),
                ('dialogue_tags', lambda rows: rows[0].update(revision=9007199254740992))]:
            with self.subTest(table=table), self.assertRaises(PackageError):
                self.f.engine.preview(self.mutate(package, table, mutate))

    def test_source_v50_package_has_no_tag_sections_and_normalizes_empty(self):
        package = self.f.export()
        def change(values):
            fixtures.historical_sections(values, 50)
        old = self.f.engine.preview(self.f.rewrite(package, change))
        conn, _ = self.target(old)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM dialogue_tags').fetchone()[0], 0)
