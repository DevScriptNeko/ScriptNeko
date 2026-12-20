"""Bounded dialogue comments and global read metadata on disposable databases."""

from unittest.mock import patch

import test_plugin_app as fixture
from test_dialogue_discussion import Scenarios as DiscussionFixtures
from scriptneko.adapters.persistence.dialogue_discussion import DiscussionRepository


class Scenarios:
    setUp = DiscussionFixtures.setUp

    def seed(self, count=205):
        ids = []
        with fixture.data().connection() as conn:
            for i in range(count):
                ids.append(
                    conn.execute(
                        "INSERT INTO translator_comments(kind,entry_id,user_id,comment_text,created_at) VALUES ('editor',?,1,?,?)",
                        (
                            self.entry["id"],
                            f"Comment {i} " + "x" * 9000,
                            f"2026-09-30 12:00:0{i % 3}",
                        ),
                    ).lastrowid
                )
            foreign = conn.execute(
                "INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review',?,?,1,'Foreign review')",
                (self.entry["document_id"], str(self.entry["id"])),
            ).lastrowid
        return ids, foreign

    def test_pages_keep_chronology_global_metadata_and_exclude_review(self):
        ids, foreign = self.seed()
        expected = [
            ids[i] for group in range(3) for i in range(len(ids)) if i % 3 == group
        ]
        default = self.member.get(self.url).json
        self.assertEqual(
            (
                default["total"],
                default["limit"],
                default["offset"],
                default["latest_id"],
            ),
            (205, 50, 200, ids[-1]),
        )
        received = []
        for offset in (0, 100, 200):
            response = self.member.get(
                self.url, query_string={"limit": 100, "offset": offset}
            )
            self.assertEqual(response.status_code, 200)
            self.assertLess(len(response.data), 1000000)
            self.assertEqual(
                (response.json["total"], response.json["latest_id"]), (205, ids[-1])
            )
            received.extend(row["id"] for row in response.json["comments"])
        self.assertEqual(received, expected)
        for identity in (ids[0], ids[23], ids[-1]):
            page = self.member.get(
                self.url, query_string={"limit": 20, "around": identity}
            ).json
            self.assertEqual(page["offset"], expected.index(identity) // 20 * 20)
            self.assertIn(identity, [row["id"] for row in page["comments"]])
        self.assertEqual(
            self.member.get(self.url + "?offset=999999999").json["offset"], 200
        )
        self.assertEqual(
            self.member.get(self.url + f"?around={foreign}").status_code, 404
        )

    def test_validation_empty_guest_revocation_and_foreign_dialogue(self):
        empty = self.member.get(self.url).json
        self.assertEqual(
            empty,
            dict(
                success=True,
                comments=[],
                total=0,
                latest_id=0,
                limit=50,
                offset=0,
            ),
        )
        ids, _ = self.seed(1)
        for query in (
            "limit=0",
            "limit=101",
            "limit=true",
            "limit=1&limit=2",
            "around=1&around=2",
            "offset=-1",
            "offset=9223372036854775808",
            "around=0",
            "around=1&offset=last",
            "q=bad",
        ):
            self.assertEqual(
                self.member.get(self.url + "?" + query).status_code, 400, query
            )
        self.assertEqual(
            self.admin.get(fixture.discussion_url("Fixture", 2**63)).status_code, 400
        )
        self.assertEqual(self.member.get(self.url + "?around=9999999").status_code, 404)
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        fixture.data().patch_project_metadata("Fixture", {"allow_guest_edit": True})
        self.assertEqual(
            self.guest.get(self.url + f"?around={ids[0]}").status_code, 200
        )
        fixture.data().patch_project_metadata("Fixture", {"allow_guest_edit": False})
        self.assertEqual(self.guest.get(self.url + "?offset=0").status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(self.url + "?offset=0").status_code, 403)
        self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})
        self.assertEqual(
            self.admin.get(
                fixture.discussion_url("Other", self.entry["id"]) + f"?around={ids[0]}"
            ).status_code,
            404,
        )

    def test_metadata_anchor_and_rows_share_a_snapshot(self):
        ids, _ = self.seed(3)
        original = DiscussionRepository.has_comment

        def interleave(repo, entry_id, identity):
            found = original(repo, entry_id, identity)
            with fixture.data().connection() as conn:
                conn.execute(
                    "INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,'Concurrent')",
                    (entry_id,),
                )
            return found

        with patch.object(DiscussionRepository, "has_comment", interleave):
            result = self.member.get(self.url + f"?around={ids[0]}").json
        self.assertEqual(
            (result["total"], len(result["comments"]), result["latest_id"]),
            (3, 3, ids[-1]),
        )
        refreshed = self.member.get(self.url).json
        self.assertEqual(refreshed["total"], 4)
        self.assertGreater(refreshed["latest_id"], ids[-1])


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
