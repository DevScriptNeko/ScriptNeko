"""Comment ownership follows IDs across colliding and changed storage labels."""

from uuid import uuid4

import test_plugin_app as fixture
from test_review_discussion import Scenarios as DiscussionFixtures
from scriptneko.adapters.persistence.review_discussion import ReviewRepository
from scriptneko.services.edits import Actor


class Scenarios:
    setUp = DiscussionFixtures.setUp
    base = staticmethod(DiscussionFixtures.base)

    def add_review(self, entry, text):
        result = self.admin.post(
            self.base(entry) + "/comments",
            json={"text": text, "operation_id": uuid4().hex},
        )
        self.assertEqual(result.status_code, 200)
        return result.json["comment_id"]

    def add_editor(self, entry, text):
        result = self.admin.post(
            f"/api/v1/projects/{entry['project_id']}/entries/{entry['id']}/comments",
            json={"text": text, "operation_id": uuid4().hex},
        )
        self.assertEqual(result.status_code, 200)
        return result.json["comment_id"]

    def seed_history(self, entry, text):
        with fixture.data().connection() as conn:
            conn.execute(
                "INSERT INTO translator_edit_history(document_id,unit_id,new_text) VALUES (?,?,?)",
                (entry["document_id"], entry["unit_id"], text),
            )
            conn.execute(
                "INSERT INTO translator_editor_history(entry_id,new_text) VALUES (?,?)",
                (entry["id"], text),
            )

    def test_project_folder_equal_to_foreign_id_does_not_share_discussion(self):
        self.runtime.projects.create(1, {"folder": self.project, "name": "Collision"})
        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document(self.project, "a.json"),
            [{"unit_id": "one", "source_text": "Other"}],
        )
        foreign = self.runtime.editing.entries(fixture.project_id(self.project))[0]
        own_review = self.add_review(self.entry, "Own review")
        own_editor = self.add_editor(self.entry, "Own editor")
        foreign_review = self.add_review(foreign, "Foreign review")
        self.add_editor(foreign, "Foreign editor")
        self.seed_history(self.entry, "Own history")
        self.seed_history(foreign, "Foreign history")

        own = self.admin.get(self.url + "/comments").json["comments"]
        self.assertEqual([row["id"] for row in own], [own_review])
        self.assertEqual(
            self.admin.get(self.url + "/history").json["history"][0]["new_text"],
            "Own history",
        )
        for entry, text in ((self.entry, "Own"), (foreign, "Foreign")):
            feed = self.admin.get(
                f"/api/v1/projects/{entry['project_id']}/activity"
            ).json
            self.assertEqual(feed["total"], 2)
            self.assertEqual({row["entry_id"] for row in feed["edits"]}, {entry["id"]})
            self.assertEqual(
                {row["comment_text"] for row in feed["edits"] if row["kind"] == "comment"},
                {text + " editor"},
            )
        for identity in (foreign_review, own_editor):
            self.assertEqual(
                self.admin.get(self.url + f"/comments?around={identity}").status_code,
                404,
            )
            self.assertEqual(
                self.admin.delete(self.url + f"/comments/{identity}").status_code,
                404,
            )
        self.assertEqual(
            self.member.get(self.base(foreign) + "/comments").status_code, 403
        )
        with fixture.data().connection() as conn:
            own_row = conn.execute(
                "SELECT kind,entry_id,document_id,unit_id FROM translator_comments WHERE id=?",
                (own_editor,),
            ).fetchone()
            review_row = conn.execute(
                "SELECT kind,entry_id,document_id,unit_id FROM translator_comments WHERE id=?",
                (own_review,),
            ).fetchone()
        self.assertEqual(tuple(own_row), ("editor", self.entry["id"], None, None))
        self.assertEqual(
            tuple(review_row), ("review", None, self.entry["document_id"], "one")
        )

    def test_changed_storage_labels_preserve_scope_and_mentions_use_current_label(self):
        review = self.add_review(self.entry, "Before moving")
        editor = self.add_editor(self.entry, "Before moving")
        self.seed_history(self.entry, "Before moving")
        with fixture.data().connection() as conn:
            conn.execute(
                "UPDATE projects SET folder=?,storage_key=?,metadata=json_set(metadata,'$.folder',?) WHERE id=?",
                ("RelocatedFixture", "relocatedfixture", "RelocatedFixture", self.project),
            )
            conn.execute(
                "UPDATE documents SET file_key=? WHERE id=?",
                ("moved/a.json", self.entry["document_id"]),
            )
        self.assertEqual(
            self.admin.get(self.url + "/comments").json["comments"][0]["id"], review
        )
        editor_url = f"/api/v1/projects/{self.project}/entries/{self.entry['id']}/comments"
        self.assertEqual(self.admin.get(editor_url).json["comments"][0]["id"], editor)
        self.assertEqual(
            self.admin.get(self.url + "/history").json["history"][0]["new_text"],
            "Before moving",
        )
        feed = self.admin.get(f"/api/v1/projects/{self.project}/activity").json
        self.assertEqual(feed["total"], 2)
        self.assertEqual({row["file_key"] for row in feed["edits"]}, {"moved/a.json"})
        self.add_editor(self.entry, "@all After moving")
        with fixture.data().connection() as conn:
            notification = conn.execute(
                "SELECT project_id,document_id,entry_id FROM translator_editor_notifications"
            ).fetchone()
        self.assertEqual(
            tuple(notification), (self.project, self.entry["document_id"], self.entry["id"])
        )
        feed = self.member.get("/api/v1/notifications").json
        self.assertEqual(feed["notifications"][0]["file_key"], "moved/a.json")
        self.assertTrue(feed["notifications"][0]["editor_url"].startswith("/editor/RelocatedFixture/?"))

        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document("RelocatedFixture", "a.json"),
            [{"unit_id": "one", "source_text": "Replacement path"}],
        )
        replacement = self.runtime.editing.entries(
            *fixture.document("RelocatedFixture", "a.json")
        )[0]
        self.assertNotEqual(replacement["document_id"], self.entry["document_id"])
        self.assertEqual(
            self.admin.get(self.base(replacement) + "/comments").json["comments"], []
        )
        self.assertEqual(
            self.admin.get(self.base(replacement) + "/history").json["history"], []
        )

    def test_review_history_and_comments_survive_absent_current_entry(self):
        external = {"document_id": self.entry["document_id"], "unit_id": "absent"}
        with fixture.data().connection() as conn:
            repo = ReviewRepository(conn)
            identity = repo.add(external, 1, "Retained review")
            conn.execute(
                "INSERT INTO translator_edit_history(document_id,unit_id,new_text) VALUES (?,?,'Retained history')",
                ReviewRepository.key(external),
            )
            page = repo.comments(external, limit=20, offset="last", around=None)
            self.assertEqual([row["id"] for row in page["comments"]], [identity])
            self.assertEqual(repo.history(external)[0]["new_text"], "Retained history")

        def adopt():
            self.runtime.editing.import_units(
                Actor(1),
                self.project,
                self.entry["document_id"],
                [{"unit_id": "absent", "source_text": "Reappeared"}],
            )
            return next(
                entry for entry in self.runtime.editing.entries(
                    self.project, self.entry["document_id"]
                ) if entry["unit_id"] == "absent"
            )

        old_entry = adopt()
        with fixture.data().connection() as conn:
            conn.execute("DELETE FROM translator_editor_entries WHERE id=?", (old_entry["id"],))
            repo = ReviewRepository(conn)
            self.assertEqual(repo.comments(external, limit=20, offset=0, around=None)["total"], 1)
            self.assertEqual(repo.history(external)[0]["new_text"], "Retained history")
        self.assertEqual(self.admin.get(self.base(old_entry) + "/comments").status_code, 404)
        new_entry = adopt()
        self.assertGreater(new_entry["id"], old_entry["id"])
        self.assertEqual(
            self.admin.get(self.base(new_entry) + "/comments").json["comments"][0]["id"],
            identity,
        )
        self.assertEqual(
            self.admin.get(self.base(new_entry) + "/history").json["history"][0]["new_text"],
            "Retained history",
        )


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
