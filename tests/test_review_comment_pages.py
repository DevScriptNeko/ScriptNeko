"""Bounded review reads preserve historical namespaces, ACL and deletion semantics."""

from unittest.mock import patch

import test_plugin_app as fixture
from test_review_discussion import Scenarios as DiscussionFixtures
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.review_discussion import ReviewRepository


class Scenarios:
    setUp = DiscussionFixtures.setUp
    base = staticmethod(DiscussionFixtures.base)

    def seed(self, count=205):
        ids = []
        with fixture.data().connection() as conn:
            for i in range(count):
                ids.append(
                    conn.execute(
                        "INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text,created_at) VALUES ('review',?,?,?,?,?)",
                        (
                            *ReviewRepository.key(self.entry),
                            1 if i % 2 else 2,
                            f"Review {i} " + "x" * 9000,
                            None if i == 0 else f"2000-01-01 12:00:0{i % 3}",
                        ),
                    ).lastrowid
                )
            foreign = conn.execute(
                "INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,'Dialogue')",
                (self.entry["id"],),
            ).lastrowid
        return ids, foreign

    def get(self, query="", client=None):
        return (client or self.member).get(self.url + "/comments" + query)

    def test_pages_order_scope_and_current_delete_permissions(self):
        ids, foreign = self.seed()
        expected = [ids[0]] + [
            ids[i] for group in range(3) for i in range(1, len(ids)) if i % 3 == group
        ]
        default = self.get().json
        self.assertEqual(
            (default["limit"], default["offset"], default["total"]), (50, 200, 205)
        )
        received = []
        for offset in (0, 100, 200):
            response = self.get(f"?limit=100&offset={offset}")
            self.assertEqual(response.status_code, 200)
            self.assertLess(len(response.data), 1000000)
            self.assertEqual(response.json["total"], 205)
            for row in response.json["comments"]:
                self.assertNotIn("user_id", row)
                self.assertEqual(row["can_delete"], ids.index(row["id"]) % 2 == 0)
                received.append(row["id"])
        self.assertEqual(received, expected)
        for identity in (ids[0], ids[23], ids[-1]):
            page = self.get(f"?limit=20&around={identity}").json
            self.assertEqual(page["offset"], expected.index(identity) // 20 * 20)
            self.assertIn(identity, [row["id"] for row in page["comments"]])
        self.assertTrue(
            all(
                row["can_delete"]
                for row in self.get(client=self.admin).json["comments"]
            )
        )
        self.assertEqual(self.get(f"?around={foreign}").status_code, 404)
        self.assertEqual(
            self.member.get(
                self.base(self.other) + f"/comments?around={ids[0]}"
            ).status_code,
            404,
        )
        self.assertEqual(self.get("?offset=9223372036854775807").json["offset"], 200)

    def test_empty_validation_and_revoked_access(self):
        self.assertEqual(
            self.get().json,
            dict(success=True, comments=[], total=0, offset=0, limit=50),
        )
        for query in (
            "limit=0",
            "limit=101",
            "limit=1.0",
            "limit=1&limit=2",
            "around=1&around=2",
            "offset=-1",
            "offset=9223372036854775808",
            "around=0",
            "around=1&offset=last",
            "q=unknown",
        ):
            self.assertEqual(self.get("?" + query).status_code, 400, query)
        for query in ([], {"limit": True}, {"around": 2}, {"offset": None}):
            with self.assertRaises(EditError):
                self.runtime.review_discussion.comments(
                    Actor(1),
                    self.project,
                    self.entry["document_id"],
                    self.entry["id"],
                    query=query,
                )
        self.assertEqual(self.get("?around=9999999").status_code, 404)
        fixture.data().patch_project_metadata("Fixture", {"allow_guest_edit": True})
        self.assertEqual(self.get(client=self.guest).status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.get("?offset=0").status_code, 403)
        self.assertEqual(
            self.admin.post(self.url + "/comments?limit=20", json={}).status_code, 400
        )
        self.assertEqual(
            self.admin.delete(self.url + "/comments/1?limit=20").status_code, 400
        )

    def test_delete_clamps_page_and_deleted_anchor_is_not_recreated(self):
        ids, _ = self.seed(21)
        page = self.get("?limit=20").json
        identity = page["comments"][0]["id"]
        self.assertEqual(page["offset"], 20)
        self.assertEqual(
            self.admin.delete(self.url + f"/comments/{identity}").status_code, 200
        )
        page = self.get("?limit=20&offset=20").json
        self.assertEqual(
            (page["total"], page["offset"], len(page["comments"])), (20, 0, 20)
        )
        self.assertEqual(self.get(f"?around={identity}").status_code, 404)
        self.assertEqual(
            self.admin.delete(self.url + f"/comments/{identity}").status_code, 200
        )
        self.assertEqual(self.get().json["total"], 20)

    def test_anchor_metadata_and_page_share_snapshot_during_delete(self):
        ids, _ = self.seed(3)
        original = ReviewRepository.comment

        def interleave(repo, identity):
            found = original(repo, identity)
            with fixture.data().connection() as conn:
                conn.execute("DELETE FROM translator_comments WHERE id=?", (identity,))
            return found

        with patch.object(ReviewRepository, "comment", interleave):
            result = self.get(f"?around={ids[0]}").json
        self.assertEqual(result["total"], 3)
        self.assertIn(ids[0], [row["id"] for row in result["comments"]])
        self.assertEqual(self.get().json["total"], 2)
        self.assertEqual(self.get(f"?around={ids[0]}").status_code, 404)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
