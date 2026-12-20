"""Real SQLite/HTTP and filesystem failure/retry scenarios, local and team."""
from fixture_data import fixture_project_id

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import uuid4
from PIL import Image
import test_plugin_app as fixture
from test_collaboration_http import PNG
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.attachments import Attachments
from scriptneko.adapters.persistence.attachments import AttachmentsWork
from scriptneko.adapters.diagnostics import report


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.service = self.runtime.attachments
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, "Fixture", 1)
        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document("Fixture", "a.json"),
            [dict(unit_id=str(i), source_text="Hello", order=i) for i in range(2)],
        )
        self.entry, self.other = [
            e["id"] for e in self.runtime.editing.entries(*fixture.document("Fixture", "a.json"))
        ]
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.base = fixture.attachments_url("Fixture", self.entry)
        self.now = 1000
        self.service.clock = lambda: self.now
        self.events = []
        self.service.emit = lambda project_id, payload: self.events.append(
            (project_id, payload)
        )

    def upload(self, operation=None, data=PNG, client=None, filename="image.png"):
        return (client or self.member).post(
            self.base,
            data={
                "file": (BytesIO(data), filename),
                "operation_id": operation or uuid4().hex,
            },
        )

    def delete(self, identity, operation=None):
        return self.admin.delete(
            self.base + f"/{identity}", json={"operation_id": operation or uuid4().hex}
        )

    def test_image_header_without_decodable_content_is_rejected_before_reservation(self):
        result = self.upload(data=b'\x89PNG\r\n\x1a\nbroken')
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.files(), [])
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM attachment_operations').fetchone()[0], 0)

    def test_image_pixel_limit_and_all_supported_formats(self):
        from test_image_validation import png, picture
        self.assertEqual(self.upload(data=png(4001, 4000)).status_code, 413)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.files(), [])
        for format, mime in [('PNG', 'image/png'), ('JPEG', 'image/jpeg'), ('GIF', 'image/gif'), ('WEBP', 'image/webp')]:
            data = picture(format)
            saved = self.upload(data=data)
            self.assertEqual(saved.status_code, 200)
            with self.member.get(self.image(saved.json['attachment_id'])) as response:
                self.assertEqual(response.content_type, mime)
                self.assertEqual(response.data, data)

    def test_thumbnail_prepared_bounded_original_preserved_and_access_rechecked(self):
        output = BytesIO()
        Image.new('RGB', (1400, 700), 'orange').save(output, 'PNG')
        original = output.getvalue()
        saved = self.upload(data=original).json
        url = self.base + '/' + str(saved['attachment_id']) + '/thumbnail'
        with patch.object(self.runtime.image_derivatives, '_render', side_effect=AssertionError('Upload must prepare thumbnail')):
            thumbnail = self.member.get(url)
        self.assertEqual(thumbnail.status_code, 200)
        with Image.open(BytesIO(thumbnail.data)) as image:
            self.assertEqual(image.size, (256, 128))
        self.assertEqual(thumbnail.content_type, 'image/webp')
        self.assertEqual(thumbnail.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.member.get(self.image(saved['attachment_id'])).data, original)
        self.assertEqual(self.member.get(url + '?width=900').status_code, 400)
        self.assertEqual(self.guest.get(url).status_code, 401)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.member.get(url).status_code, 403)
        self.delete(saved['attachment_id'])
        self.assertEqual(self.admin.get(url).status_code, 404)

    def image(self, identity):
        return self.base + f"/{identity}/content"

    def rows(self):
        return self.member.get(self.base).json["attachments"]

    def files(self):
        root = self.runtime.paths.projects / "Fixture" / "attachments" / str(self.entry)
        return list(root.iterdir()) if root.exists() else []

    def test_concurrent_identical_upload_is_one_file_receipt_and_row(self):
        operation = uuid4().hex

        def send():
            return self.service.upload(
                Actor(2), self.project, self.entry, operation, BytesIO(PNG), "x.png"
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(send) for _ in range(2)]
            values = [f.result(timeout=10) for f in futures]
        self.assertEqual(values[0], values[1])
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.files()[0].read_bytes(), PNG)
        self.assertEqual(len(self.events), 1)

    def test_retry_is_bound_to_bytes_and_does_not_resurrect_deleted_image(self):
        operation = uuid4().hex
        first = self.upload(operation)
        self.assertEqual(first.status_code, 200)
        identity = first.json["attachment_id"]
        self.assertEqual(self.upload(operation, data=PNG + b"other").status_code, 409)
        self.assertEqual(self.delete(identity).status_code, 200)
        self.assertEqual(self.upload(operation).json, first.json)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.files(), [])

    def test_committed_receipts_survive_entry_deletion_but_require_current_authority(self):
        operation = uuid4().hex
        uploaded = self.upload(operation)
        self.assertEqual(uploaded.status_code, 200, uploaded.json)
        with fixture.data().connection() as conn:
            conn.execute('DELETE FROM translator_editor_entries WHERE id=?', (self.entry,))
        self.assertEqual(self.upload(operation).json, uploaded.json)
        self.assertEqual(self.upload().status_code, 404)
        fixture.data().revoke(2, 'Fixture')
        self.assertEqual(self.upload(operation).status_code, 403)
        self.service.tick()
        self.assertEqual(self.files(), [])

    def test_publish_failure_and_commit_failure_can_resume_reservation(self):
        operation = uuid4().hex
        with patch(
            "scriptneko.adapters.attachment_images.os.replace",
            side_effect=OSError("private path"),
        ):
            response = self.upload(operation)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.get_data(as_text=True))
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.files(), [])
        with patch.object(
            AttachmentsWork,
            "commit",
            side_effect=sqlite3.OperationalError("commit failed"),
        ):
            response = self.upload(operation)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.rows(), [])
        self.assertEqual(len(self.files()), 1)  # Owned by the durable pending journal.
        first = self.upload(operation)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.upload(operation).json, first.json)
        self.assertEqual(len(self.files()), 1)

    def test_ambiguous_commit_does_not_delete_a_committed_image(self):
        operation = uuid4().hex
        commit = AttachmentsWork.commit
        calls = 0

        def uncertain(work):
            nonlocal calls
            calls += 1
            commit(work)
            if calls == 2:
                raise sqlite3.OperationalError("Lost commit acknowledgement")

        with patch.object(AttachmentsWork, "commit", uncertain):
            self.assertEqual(self.upload(operation).status_code, 503)
        self.assertEqual(len(self.rows()), 1)
        result = self.upload(operation)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(
            self.member.get(self.image(result.json["attachment_id"])).data, PNG
        )

    def test_abandoned_publication_is_expired_and_cleaned_after_restart(self):
        operation = uuid4().hex
        with patch(
            "scriptneko.adapters.attachment_images.os.replace",
            side_effect=OSError("failure"),
        ):
            self.upload(operation)
        with patch.object(
            AttachmentsWork, "commit", side_effect=sqlite3.OperationalError("failed")
        ):
            self.upload(operation)
        self.assertEqual(len(self.files()), 1)
        self.now += 86401
        restarted = Attachments(
            self.service.work,
            self.service.images,
            self.service.emit,
            self.service.report,
            lambda: self.now,
        )
        restarted.tick()
        self.assertEqual(self.files(), [])
        self.assertEqual(self.upload(operation).status_code, 409)
        self.assertEqual(self.upload().status_code, 200)

    def test_delete_failure_is_durable_cleanup_without_serving_removed_image(self):
        identity = self.upload().json["attachment_id"]
        operation = uuid4().hex
        with patch.object(
            self.service.images, "remove", side_effect=PermissionError("busy")
        ):
            first = self.delete(identity, operation)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.rows(), [])
        # The HTTP support root lists diagnostic options; cleanup counters are
        # collected by the allowlisted report used inside a support bundle.
        support = report(self.runtime.paths.root, self.runtime)["attachments"]
        self.assertEqual(support["pending_cleanup"], 1)
        self.assertEqual(support["cleanup_errors"], 1)
        self.assertEqual(self.member.get(self.image(identity)).status_code, 404)
        self.assertEqual(self.delete(identity, operation).json, first.json)
        self.now += 31
        self.service.tick()
        self.assertEqual(self.files(), [])

    def test_delete_commit_failure_preserves_metadata_and_image(self):
        identity = self.upload().json["attachment_id"]
        operation = uuid4().hex
        with patch.object(
            AttachmentsWork, "commit", side_effect=sqlite3.OperationalError("fail")
        ):
            self.assertEqual(self.delete(identity, operation).status_code, 503)
        self.assertEqual(self.member.get(self.image(identity)).data, PNG)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.delete(identity, operation).status_code, 200)

    def test_read_and_upload_reauthorize_after_io(self):
        identity = self.upload().json["attachment_id"]
        original = self.service.images.read

        def revoke(row):
            result = original(row)
            fixture.data().revoke(2, "Fixture")
            return result

        with patch.object(self.service.images, "read", side_effect=revoke):
            self.assertEqual(self.member.get(self.image(identity)).status_code, 403)
        fixture.data().grant(2, "Fixture", 1)

        class DisabledStream(BytesIO):
            def read(inner, size):
                fixture.set_project_features("Fixture", allow_user_uploads=False)
                return super().read(size)

        with self.assertRaises(EditError) as error:
            self.service.upload(
                Actor(2),
                self.project,
                self.entry,
                uuid4().hex,
                DisabledStream(PNG),
                "a.png",
            )
        self.assertEqual(error.exception.code, "forbidden")
        self.assertEqual(len(self.rows()), 1)

    def test_guest_policy_preserves_signed_in_public_editor_uploads(self):
        identity = self.upload().json["attachment_id"]
        fixture.patch_guest_policy(
            self.admin, "Fixture", allow_guest_edit=True, password="first-fixture-password"
        )
        self.assertEqual(self.guest.get(self.image(identity)).status_code, 401)
        self.assertEqual(
            self.guest.post(
                fixture.guest_entry_url(), json={"password": "first-fixture-password"}
            ).status_code,
            200,
        )
        self.assertEqual(self.guest.get(self.image(identity)).data, PNG)
        self.assertEqual(self.upload(client=self.guest).status_code, 403)
        fixture.data().revoke(2, "Fixture")
        self.assertEqual(self.upload().status_code, 403)
        self.member.post(fixture.guest_entry_url(), json={"password": "first-fixture-password"})
        self.assertEqual(self.upload().status_code, 200)
        fixture.patch_guest_policy(self.admin, "Fixture", password="second-fixture-password")
        self.assertEqual(self.upload().status_code, 403)

    def test_resource_validation_headers_and_removed_routes(self):
        uploaded = self.upload().json
        identity = uploaded["attachment_id"]
        import jsonschema

        schemas = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/attachments.openapi.json"
            ).read_text(encoding="utf-8")
        )["components"]["schemas"]
        jsonschema.Draft202012Validator(schemas["CommandResult"]).validate(uploaded)
        jsonschema.Draft202012Validator(schemas["AttachmentList"]).validate(
            self.member.get(self.base).json
        )
        response = self.member.get(self.image(identity))
        self.assertEqual(response.mimetype, "image/png")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.runtime.projects.create(1, {'name': 'Other', 'folder': 'Other'})
        _, foreign_document = fixture.document('Other', 'secret.json')
        with fixture.data().connection() as conn, self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO translator_editor_attachments(entry_id,document_id,filename) VALUES (?,?,'hidden.png')",
                (self.entry, foreign_document),
            )
        self.assertEqual(len(self.rows()), 1)
        wrong = fixture.attachments_url("Fixture", self.other, identity)
        self.assertEqual(self.admin.get(wrong + "/content").status_code, 404)
        self.assertEqual(
            self.admin.delete(wrong, json={"operation_id": uuid4().hex}).status_code,
            404,
        )
        self.assertEqual(
            self.upload(data=b"<html>wrong", filename="x.png").status_code, 400
        )
        self.assertEqual(
            self.upload(data=PNG + b"x" * (8 * 1024 * 1024)).status_code, 413
        )
        self.assertEqual(self.upload(operation="bad").status_code, 400)
        self.assertEqual(self.member.get(self.base + "?folder=Other").status_code, 400)
        self.assertEqual(
            self.member.post(
                self.base,
                data={"file": (BytesIO(PNG), "x.png"), "operation_id": uuid4().hex},
                headers={"X-CSRF-Token": "bad"},
            ).status_code,
            403,
        )
        for path, method in [
            (f"/editor/Fixture/api/attachments/{self.entry}", "GET"),
            (f"/editor/Fixture/api/attachments/{self.entry}", "POST"),
            (f"/editor/Fixture/api/attachments/file/{identity}", "DELETE"),
            (f"/editor/Fixture/attachment/{identity}", "GET"),
        ]:
            self.assertEqual(self.admin.open(path, method=method).status_code, 404)

    def test_entry_cascade_schedules_cleanup_of_legacy_metadata(self):
        self.upload()
        with fixture.data().connection() as conn:
            conn.execute(
                "DELETE FROM translator_editor_entries WHERE id=?", (self.entry,)
            )
        self.assertEqual(len(self.files()), 1)
        self.service.tick()
        self.assertEqual(self.files(), [])

    def test_committed_invalidations_retry_after_transport_failure(self):
        with patch.object(
            self.service, "emit", side_effect=RuntimeError("socket offline")
        ):
            result = self.upload()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.events, [])
        self.now += 31
        self.service.tick()
        self.assertEqual(
            self.events, [(self.project, dict(entry_id=self.entry, document_id=fixture.document('Fixture', 'a.json')[1]))]
        )
        self.service.tick()
        self.assertEqual(len(self.events), 1)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
