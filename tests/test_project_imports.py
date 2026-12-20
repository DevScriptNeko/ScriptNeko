"""Real archive publication, retries and draft completion in local/team profiles."""
from fixture_data import fixture_project_id

from fixture_data import FixtureData

from contextlib import contextmanager
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import shutil
import stat
import subprocess
import sys
from unittest.mock import patch
import zipfile
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork


def archive(entries=None):
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as output:
        for name, content in (
            entries
            if entries is not None
            else [("scenes/a.json", '{"entries":[{"id":"one","text":"Hello"}]}')]
        ):
            # Replay must send byte-identical ZIPs even across clock ticks.
            # Keep explicit metadata for entries such as synthetic links.
            entry = zipfile.ZipInfo(name) if isinstance(name, str) else name
            output.writestr(entry, content)
    return stream.getvalue()


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = self.app.extensions["scriptneko"]
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.url = "/api/v1/projects/imports"
        self.zip = archive()

    def upload(
        self, folder="日本語", *, token="a" * 32, content=None, client=None, **kwargs
    ):
        return (client or self.client).post(
            self.url,
            data={
                "name": "Literal <project>",
                "folder": folder,
                "upload_id": token,
                "file": (
                    BytesIO(self.zip if content is None else content),
                    "archive.zip",
                ),
            },
            **kwargs,
        )

    def test_import_replay_and_finalize_preserve_identity_files_and_settings(self):
        first = self.upload()
        self.assertEqual(first.status_code, 201, first.json)
        project = first.json["project"]
        self.assertEqual(first.json["files"], ["scenes/a.json"])
        self.assertEqual(project["folder"], "日本語")
        self.assertEqual(project["status"], "draft")
        path = self.runtime.paths.projects / "日本語/scenes/a.json"
        path.write_text("Changed after upload")
        replay = self.upload()
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json["project"]["id"], project["id"])
        self.assertEqual(path.read_text(), "Changed after upload")
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "日本語", {"engine": "deepseek", "custom_metadata": "preserved"}
        )
        finalize = first.headers["Location"] + "/finalize"
        self.assertEqual(
            self.client.post(finalize, json={"templates": ["fixture"]}).status_code, 200
        )
        result = self.client.post(finalize, json={"templates": ["fixture"]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["status"], "active")
        self.assertEqual(result.json["engine"], "deepseek")
        self.assertNotIn('template', self.runtime.project_catalog.get(fixture_project_id(self.runtime, "日本語")))
        self.assertEqual(self.runtime.project_catalog.get(fixture_project_id(self.runtime, "日本語"))['templates'], ['fixture'])
        self.assertNotIn(
            "_archive_import",
            json.dumps(self.client.get(first.headers["Location"]).json),
        )
        self.assertEqual(
            self.runtime.project_catalog.get(fixture_project_id(self.runtime, "日本語"))["custom_metadata"], "preserved"
        )
        self.assertEqual(list(self.runtime.paths.root.glob("project-import-*")), [])

    def test_exfat_rejects_new_archive_before_staging_but_preserves_replay(self):
        first = self.upload('ExfatReplay')
        self.assertEqual(first.status_code, 201, first.json)
        with patch('scriptneko.adapters.project_archives.filesystem_name', return_value='exFAT'):
            replay = self.upload('ExfatReplay')
            with patch.object(self.runtime.project_archives, 'stage', side_effect=AssertionError('staging was reached')):
                rejected = self.upload('ExfatNew', token='b' * 32)
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json['project']['id'], first.json['project']['id'])
        self.assertEqual(rejected.status_code, 409, rejected.json)
        self.assertEqual(rejected.json['code'], 'unsupported_filesystem')
        self.assertFalse((self.runtime.paths.projects / 'ExfatNew').exists())

    def test_archive_context_is_imported_once_before_publication(self):
        content = archive([('scene.json', '{}'), ('prompt.txt', 'Imported rules'),
                           ('characters.csv', 'Alice,Gender: F. Narrator\n'),
                           ('glossary.csv', 'Hello,Czesc\n'), ('glossary.ja.de.csv', '猫,Katze\n')])
        result = self.upload('WithContext', content=content)
        self.assertEqual(result.status_code, 201, result.json)
        value = self.runtime.project_configuration.context(fixture_project_id(self.runtime, 'WithContext'))
        self.assertEqual(value['prompt'], 'Imported rules')
        self.assertEqual([{key: row[key] for key in ('name', 'gender', 'desc')} for row in value['characters']],
                         [dict(name='Alice', gender='F', desc='Narrator')])
        self.assertEqual(value['characters'][0]['speakers'], ['Alice'])
        self.assertEqual(value['glossary'], [dict(term='Hello', trans='Czesc')])
        base = result.headers['Location']
        self.client.post(base + '/finalize', json={'templates': ['fixture']})
        current = self.client.get(base + '/configuration').json
        self.assertEqual(self.client.patch(base + '/configuration', json={'revision': current['revision'], 'prompt': 'Edited'}).status_code, 200)
        self.assertEqual(self.upload('WithContext', content=content).status_code, 200)
        self.assertEqual(self.runtime.project_configuration.context(fixture_project_id(self.runtime, 'WithContext'))['prompt'], 'Edited')
        self.assertEqual(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'WithContext'))['_glossaries']['pairs']['ja:de']['terms'][0]['translation'], 'Katze')

    def test_invalid_archive_context_has_no_project_or_publication_and_can_be_fixed(self):
        content = archive([('scene.json', '{}'), ('characters.csv', 'Alice,desc,extra\n')])
        result = self.upload('BadContext', content=content)
        self.assertEqual(result.status_code, 400, result.json)
        self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'BadContext')))
        self.assertFalse((self.runtime.paths.projects / 'BadContext').exists())
        content = archive([('scene.json', '{}'), ('characters.csv', 'Alice,F\n')])
        self.assertEqual(self.upload('BadContext', content=content).status_code, 201)

    def crash_import(self, folder, phase):
        source = self.runtime.paths.root / 'crash-fixture.zip'
        source.write_bytes(self.zip)
        child = subprocess.run([sys.executable, str(Path(__file__).with_name('project_import_crash.py')),
            str(self.runtime.paths.database), str(self.runtime.paths.projects), str(source), folder, phase],
            capture_output=True, timeout=30)
        self.assertEqual(child.returncode, 73, child.stderr.decode(errors='replace'))

    def test_process_crash_after_publication_resumes_same_upload(self):
        self.crash_import('Interrupted', 'after_publish')
        target = self.runtime.paths.projects / 'Interrupted/scenes/a.json'
        before = target.read_bytes()
        self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Interrupted')))
        result = self.upload('Interrupted')
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(self.upload('Interrupted').json['project']['id'], result.json['project']['id'])

    def journal_path(self, folder):
        key = hashlib.sha256(folder.casefold().encode('utf-8')).hexdigest()
        return self.runtime.paths.root / 'import-recovery' / (key + '.json')

    def test_interrupted_upload_resumes_after_offline_migration_and_backup_restore(self):
        import tempfile
        from scriptneko import create_app
        from scriptneko.bootstrap.migration import migrate_data
        from scriptneko.bootstrap.recovery import create_backup, restore_backup
        self.crash_import('Portable', 'after_publish')
        self.runtime.close()
        original = self.journal_path('Portable').read_bytes()
        source_bytes = (self.runtime.paths.projects / 'Portable/scenes/a.json').read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            migrate_data(self.runtime.paths.root, root / 'moved')
            code_root = Path(__file__).resolve().parents[1]
            code = {name:code_root / name for name in ('app.py','pyproject.toml','uv.lock','source-manifest.json')}
            create_backup(self.runtime.paths.root, root / 'backup.zip', code_files=code, version='fixture')
            backup_bytes = (root / 'backup.zip').read_bytes()
            restore_backup(root / 'backup.zip', root / 'restored')
            for destination in (root / 'moved', root / 'restored/data'):
                with self.subTest(destination=destination.name):
                    app = create_app(destination, testing=True, environ={})
                    app.config['SCRIPTNEKO_PROFILE'] = self.profile
                    app.test_client_class = fixture.BrowserClient
                    try:
                        client = app.test_client()
                        fixture.authenticate(client)
                        target = destination / 'projects/Portable/scenes/a.json'
                        target.write_text('Changed after controlled copy')
                        self.assertEqual(self.upload('Portable', client=client).status_code, 409)
                        self.assertEqual(target.read_text(), 'Changed after controlled copy')
                        target.write_bytes(source_bytes)
                        first = self.upload('Portable', client=client)
                        self.assertEqual(first.status_code, 201, first.json)
                        replay = self.upload('Portable', client=client)
                        self.assertEqual(replay.status_code, 200, replay.json)
                        self.assertEqual(first.json['project']['id'], replay.json['project']['id'])
                        self.assertEqual((destination / 'projects/Portable/scenes/a.json').read_bytes(), source_bytes)
                    finally:
                        app.extensions['scriptneko'].close()
            self.assertEqual((root / 'backup.zip').read_bytes(), backup_bytes)
        self.assertEqual(self.journal_path('Portable').read_bytes(), original)
        self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Portable')))

    def test_process_crash_before_publish_and_after_commit_are_retryable(self):
        self.crash_import('Before', 'before_publish')
        self.assertFalse((self.runtime.paths.projects / 'Before').exists())
        self.assertTrue(self.journal_path('Before').is_file())
        self.assertEqual(self.upload('Before').status_code, 201)
        self.assertFalse(self.journal_path('Before').exists())
        self.crash_import('Committed', 'after_commit')
        identity = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Committed'))['id']
        target = self.runtime.paths.projects / 'Committed/scenes/a.json'
        target.write_text('Later edits must survive a receipt replay')
        self.assertTrue(self.journal_path('Committed').is_file())
        result = self.upload('Committed')
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json['project']['id'], identity)
        self.assertEqual(target.read_text(), 'Later edits must survive a receipt replay')
        self.assertFalse(self.journal_path('Committed').exists())

    def test_recovery_never_adopts_modified_or_replaced_directories(self):
        for mode in ('changed', 'added', 'removed', 'empty-directory', 'replaced'):
            with self.subTest(mode=mode):
                folder = 'Altered-' + mode
                self.crash_import(folder, 'after_publish')
                target = self.runtime.paths.projects / folder
                source = target / 'scenes/a.json'
                if mode == 'changed':
                    source.write_text('External edit')
                elif mode == 'added':
                    (target / 'private.bin').write_bytes(b'Preserve')
                elif mode == 'removed':
                    source.unlink()
                elif mode == 'empty-directory':
                    (target / 'new-directory').mkdir()
                else:
                    moved = self.runtime.paths.root / 'original-directory'
                    target.rename(moved)
                    shutil.copytree(moved, target)
                before = {p.relative_to(target).as_posix():p.read_bytes() for p in target.rglob('*') if p.is_file()}
                result = self.upload(folder)
                self.assertEqual(result.status_code, 409, result.json)
                self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, folder)))
                self.assertEqual(before, {p.relative_to(target).as_posix():p.read_bytes() for p in target.rglob('*') if p.is_file()})
                self.assertTrue(target.exists())
                self.assertTrue(self.journal_path(folder).exists())

    def test_pending_intent_binds_request_and_rechecks_current_authorization(self):
        self.crash_import('Bound', 'after_publish')
        self.assertEqual(self.upload('Bound', token='b' * 32).status_code, 409)
        self.assertEqual(self.upload('Bound', content=archive([('other.txt', 'Other')])).status_code, 409)
        self.assertEqual(self.upload('bound').status_code, 409)
        changed_name = self.client.post(self.url, data={'name':'Different', 'folder':'Bound',
            'upload_id':'a' * 32, 'file':(BytesIO(self.zip), 'archive.zip')})
        self.assertEqual(changed_name.status_code, 409)
        other = fixture.data().user('recovery-admin', 'synthetic-password', 'admin', created_by=1)
        client = self.app.test_client()
        with client.session_transaction() as session:
            session.update(fixture.seed_session(fixture.credential_user(other)))
        self.assertEqual(self.upload('Bound', client=client).status_code, 409)
        fixture.data().active(1, False)
        self.assertEqual(self.upload('Bound').status_code, 401)
        self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Bound')))
        self.assertTrue(self.journal_path('Bound').exists())

    def test_recovery_commit_failure_and_ambiguous_commit_preserve_files(self):
        self.crash_import('RetryCommit', 'after_publish')
        with patch.object(ProjectsUnitOfWork, 'commit', side_effect=sqlite3.OperationalError('Synthetic')):
            self.assertEqual(self.upload('RetryCommit').status_code, 503)
        self.assertTrue((self.runtime.paths.projects / 'RetryCommit/scenes/a.json').is_file())
        self.assertTrue(self.journal_path('RetryCommit').is_file())
        self.assertEqual(self.upload('RetryCommit').status_code, 201)
        commit = ProjectsUnitOfWork.commit
        def committed_then_failed(work):
            commit(work)
            raise sqlite3.OperationalError('Synthetic failure after commit')
        with patch.object(ProjectsUnitOfWork, 'commit', committed_then_failed):
            self.assertEqual(self.upload('UncertainCommit').status_code, 503)
        self.assertIsNotNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'UncertainCommit')))
        self.assertTrue((self.runtime.paths.projects / 'UncertainCommit/scenes/a.json').is_file())
        self.assertEqual(self.upload('UncertainCommit').status_code, 200)

    def test_concurrent_recovery_creates_one_project_and_cleans_only_its_intent(self):
        self.crash_import('Concurrent', 'after_publish')
        unrelated = self.journal_path('Unrelated')
        unrelated.write_text('Preserve unrelated recovery evidence')
        values = {'name':'Literal <project>', 'folder':'Concurrent', 'upload_id':'a' * 32}
        def retry():
            return self.runtime.project_imports.upload(1, values, BytesIO(self.zip))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _:retry(), range(2)))
        self.assertEqual(sorted(created for _, created in results), [False, True])
        self.assertEqual(results[0][0]['project']['id'], results[1][0]['project']['id'])
        self.assertFalse(self.journal_path('Concurrent').exists())
        self.assertEqual(unrelated.read_text(), 'Preserve unrelated recovery evidence')

    def test_corrupt_or_unknown_intent_fails_closed_without_touching_project(self):
        self.crash_import('CorruptIntent', 'after_publish')
        path = self.journal_path('CorruptIntent')
        original = path.read_bytes()
        malformed = [json.dumps(json.loads(original) | changes).encode() for changes in
                     ({'version':True}, {'directory_id':None}, {'directory_id':[1, 0]},
                      {'directory_id':[True, 1]}, {'unexpected':'field'})]
        for value in (b'broken', b'[]', b'{"version":2}', b'x' * 16385, *malformed):
            with self.subTest(value=value[:20]):
                path.write_bytes(value)
                self.assertEqual(self.upload('CorruptIntent').status_code, 409)
                self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'CorruptIntent')))
                self.assertTrue((self.runtime.paths.projects / 'CorruptIntent/scenes/a.json').is_file())
                self.assertEqual(path.read_bytes(), value)
        path.write_bytes(original)
        self.assertEqual(self.upload('CorruptIntent').status_code, 201)

    def test_recovery_preserves_unicode_binary_metadata_and_empty_directories(self):
        self.zip = archive([('sceny/日本語.json', '{"text":"Zażółć"}'),
                            ('settings.json', '{"custom":"keep"}'),
                            ('assets/image.bin', b'\x00\xff\x01'), ('empty/', '')])
        self.crash_import('日本語Recovery', 'after_publish')
        result = self.upload('日本語Recovery')
        self.assertEqual(result.status_code, 201, result.json)
        target = self.runtime.paths.projects / '日本語Recovery'
        self.assertEqual((target / 'assets/image.bin').read_bytes(), b'\x00\xff\x01')
        self.assertTrue((target / 'empty').is_dir())
        self.assertEqual((target / 'settings.json').read_text(), '{"custom":"keep"}')

    def test_intent_write_failure_prevents_publication_and_cleanup_failure_is_retryable(self):
        with patch('scriptneko.adapters.project_import_recovery.atomic_write', side_effect=PermissionError('Synthetic')):
            self.assertEqual(self.upload('NoIntent').status_code, 503)
        self.assertFalse((self.runtime.paths.projects / 'NoIntent').exists())
        self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'NoIntent')))
        self.assertEqual(self.upload('NoIntent').status_code, 201)
        unlink = Path.unlink
        journal = self.journal_path('Cleanup')
        def denied(path, *args, **kwargs):
            if path == journal:
                raise PermissionError('Synthetic cleanup failure')
            return unlink(path, *args, **kwargs)
        with patch.object(Path, 'unlink', denied):
            result = self.upload('Cleanup')
        self.assertEqual(result.status_code, 201, result.json)
        self.assertTrue(journal.exists())
        self.assertEqual(self.upload('Cleanup').status_code, 200)
        self.assertFalse(journal.exists())

    def test_collision_never_overwrites_registered_unregistered_or_retired_files(self):
        marker = self.runtime.paths.projects / "Fixture/scenes"
        marker.mkdir()
        (marker / "a.json").write_text("Keep me")
        self.assertEqual(self.upload("Fixture").status_code, 409)
        self.assertEqual((marker / "a.json").read_text(), "Keep me")
        foreign = self.runtime.paths.projects / "Unregistered"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("Unregistered")
        self.assertEqual(self.upload("Unregistered").status_code, 409)
        self.assertEqual((foreign / "keep.txt").read_text(), "Unregistered")
        first = self.upload("Retired")
        self.client.delete(first.headers["Location"], json={"delete_folder": True})
        self.assertEqual(self.upload("Retired").status_code, 409)
        self.assertFalse((self.runtime.paths.projects / "Retired").exists())
        self.assertNotIn(
            "Unregistered",
            {p["folder"] for p in self.client.get("/api/v1/projects").json["items"]},
        )

    def test_retry_must_match_actor_archive_name_and_token(self):
        self.assertEqual(self.upload("Retry").status_code, 201)
        self.assertEqual(self.upload("Retry", token="b" * 32).status_code, 409)
        self.assertEqual(
            self.upload(
                "Retry", content=archive([("other.txt", "Different")])
            ).status_code,
            409,
        )
        other = fixture.data().user(
            "other-admin", "synthetic-password", "admin", created_by=1
        )
        # Use a real second admin session, not a bypass of service authorization.
        user = fixture.credential_user(other)
        client = self.app.test_client()
        with client.session_transaction() as session:
            session.update(fixture.seed_session(user))
        self.assertEqual(self.upload("Retry", client=client).status_code, 409)

    def test_unsafe_corrupt_duplicate_and_oversized_archives_leave_no_project(self):
        compressed = BytesIO()
        with zipfile.ZipFile(
            compressed, "w", compression=zipfile.ZIP_DEFLATED
        ) as output:
            output.writestr("a.txt", "hello")
        corrupt = bytearray(compressed.getvalue())
        corrupt[35] = 7  # Reserved DEFLATE block type after the local header/name.
        linked = zipfile.ZipInfo("link")
        linked.create_system = 3
        linked.external_attr = (stat.S_IFLNK | 0o777) << 16
        for content in (
            archive([("good.txt", "safe"), ("../outside", "bad")]),
            archive([("a", "x"), ("A", "y")]),
            archive([("a", "x"), ("a/b", "y")]),
            archive([(linked, "outside")]),
            b"not a zip",
            bytes(corrupt),
            archive([("A/x.txt", "x"), ("a/y.txt", "y")]),
        ):
            with self.subTest(content=content[:12]):
                self.assertEqual(
                    self.upload("Invalid", content=content).status_code, 400
                )
                self.assertFalse((self.runtime.paths.projects / "Invalid").exists())
        with patch.object(self.runtime.project_archives, "max_files", 0):
            self.assertEqual(self.upload("TooLarge").status_code, 413)
        self.assertEqual(list(self.runtime.paths.root.glob("project-import-*")), [])
        self.assertEqual(len(self.client.get("/api/v1/projects").json["items"]), 1)

    def test_failed_commit_preserves_owned_directory_and_retry_can_succeed(self):
        with patch.object(
            ProjectsUnitOfWork,
            "commit",
            side_effect=sqlite3.OperationalError("SECRET DB path"),
        ):
            result = self.upload("Rollback")
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("SECRET", result.get_data(as_text=True))
        self.assertTrue((self.runtime.paths.projects / "Rollback/scenes/a.json").exists())
        self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Rollback')))
        self.assertEqual(self.upload("Rollback").status_code, 201)
        with patch(
            "scriptneko.adapters.project_archives.StagedArchive.publish",
            side_effect=PermissionError("SECRET disk"),
        ):
            result = self.upload("Denied")
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("SECRET", result.get_data(as_text=True))

    def test_auth_csrf_and_revocation_during_extraction(self):
        self.assertEqual(self.upload(client=self.app.test_client()).status_code, 401)
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertEqual(self.upload(client=member).status_code, 403)
        self.assertEqual(
            self.upload(headers={"X-CSRF-Token": "wrong"}).status_code, 403
        )
        self.assertEqual(
            self.upload(headers={"Origin": "https://foreign.invalid"}).status_code, 403
        )
        stage = self.runtime.project_archives.stage

        @contextmanager
        def revoke(stream, **options):
            with stage(stream, **options) as staged:
                fixture.data().active(1, False)
                yield staged

        with patch.object(self.runtime.project_archives, "stage", revoke):
            self.assertEqual(self.upload("Revoked").status_code, 401)
        self.assertFalse((self.runtime.paths.projects / "Revoked").exists())

    def test_finalize_rejects_missing_invalid_recipe_and_paused_project_without_changes(
        self,
    ):
        result = self.upload("Draft")
        url = result.headers["Location"] + "/finalize"
        for templates in (
            None,
            [],
            ["missing"],
            ["fixture", "fixture"],
            "fixture",
            [False],
        ):
            self.assertEqual(
                self.client.post(url, json={"templates": templates}).status_code, 400
            )
            self.assertEqual(
                self.client.get(result.headers["Location"]).json["status"], "draft"
            )
        self.assertEqual(
            self.client.post(
                "/api/v1/projects/missing/finalize", json={"templates": ["fixture"]}
            ).status_code,
            404,
        )
        self.client.patch(
            result.headers["Location"] + "/status", json={"status": "paused"}
        )
        self.assertEqual(
            self.client.post(url, json={"templates": ["fixture"]}).status_code, 409
        )
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertEqual(
            member.post(url, json={"templates": ["fixture"]}).status_code, 403
        )
        for old in ("/projects/create", "/projects/init_upload", "/projects/finalize"):
            self.assertEqual(self.client.post(old, json={}).status_code, 404)

    def test_published_schema_and_invalid_multipart(self):
        document = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/projects.openapi.json"
            ).read_text(encoding="utf-8")
        )
        result = self.upload("Schema")
        Draft202012Validator(
            {
                "$ref": "#/components/schemas/ProjectImport",
                "components": document["components"],
            }
        ).validate(result.json)
        self.assertEqual(
            self.client.post(self.url, json={"folder": "NoArchive"}).status_code, 400
        )
        self.assertEqual(self.upload("BadToken", token="bad").status_code, 400)
        self.assertEqual(self.upload("../BadPath").status_code, 400)

    def test_exact_http_multipart_limit_and_one_extra_byte(self):
        import tempfile
        limit = self.app.config['MAX_CONTENT_LENGTH']
        self.assertEqual(limit, 64 * 1024 * 1024)
        boundary = 'scriptneko-synthetic-boundary'
        fields = {'name':'Boundary', 'folder':'Boundary', 'upload_id':'a' * 32}
        header = ''.join(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
                         for key, value in fields.items()).encode()
        header += f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="sample.zip"\r\nContent-Type: application/zip\r\n\r\n'.encode()
        suffix = f'\r\n--{boundary}--\r\n'.encode()
        for extra in (1, 0):
            with tempfile.TemporaryFile() as body:
                body.write(header)
                body.seek(limit + extra - len(suffix) - len(self.zip))
                body.write(self.zip)
                body.write(suffix)
                body.seek(0)
                result = self.client.post(self.url, input_stream=body, content_length=limit + extra,
                    content_type=f'multipart/form-data; boundary={boundary}')
            self.assertEqual(result.status_code, 413 if extra else 201, result.get_data(as_text=True)[:200])
            if extra:
                self.assertFalse((self.runtime.paths.projects / 'Boundary').exists())
                self.assertIsNone(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Boundary')))
        self.assertEqual((self.runtime.paths.projects / 'Boundary/scenes/a.json').read_bytes(),
                         zipfile.ZipFile(BytesIO(self.zip)).read('scenes/a.json'))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
