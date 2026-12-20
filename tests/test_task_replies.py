"""Reply paging on real local/team databases, without opening installation data."""

from unittest.mock import patch

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.services.edits import Actor, EditError


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def seed(self, count=205):
        task = self.create().json["task_id"]
        with fixture.data().connection() as conn:
            conn.executemany(
                "INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,1,?)",
                [(task, f"Reply {i} " + "x" * 9900) for i in range(count)],
            )
            ids = [
                row[0]
                for row in conn.execute(
                    "SELECT id FROM translator_task_comments WHERE task_id=? ORDER BY id",
                    (task,),
                )
            ]
        return task, ids

    def test_bounded_pages_latest_clamping_and_saved_reply_location(self):
        task, ids = self.seed()
        url = self.base + f"/{task}/comments"
        default = self.member.get(url).json
        self.assertEqual(
            (default["total"], default["offset"], default["limit"]), (205, 200, 50)
        )
        self.assertEqual([row["id"] for row in default["comments"]], ids[200:])
        received = []
        for offset in (0, 100, 200):
            response = self.member.get(
                url, query_string={"limit": 100, "offset": offset}
            )
            self.assertEqual(response.status_code, 200)
            self.assertLess(len(response.data), 1100000)
            self.assertEqual(response.json["total"], 205)
            received.extend(row["id"] for row in response.json["comments"])
        self.assertEqual(received, ids)
        self.assertEqual(
            self.member.get(url + "?limit=100&offset=999999").json["offset"], 200
        )
        for index in (0, 20, 199, 204):
            page = self.member.get(
                url, query_string={"limit": 20, "around": ids[index]}
            ).json
            self.assertEqual(page["offset"], index // 20 * 20)
            self.assertIn(ids[index], [row["id"] for row in page["comments"]])
        # An acknowledged retry must still locate its old reply after many new replies.
        self.assertEqual(
            self.member.get(url, query_string={"around": ids[0]}).json["offset"], 0
        )

    def test_validation_empty_thread_and_foreign_reply_do_not_leak(self):
        task, ids = self.seed(1)
        with self.assertRaises(EditError):
            self.runtime.tasks.read(Actor(1), self.project, comments=True)
        for query in (
            {"around": None},
            {"around": True},
            {"offset": []},
            {"limit": False},
        ):
            with self.assertRaises(EditError):
                self.runtime.tasks.read(
                    Actor(1), self.project, task, comments=True, query=query
                )

        empty = self.create().json["task_id"]
        url = self.base + f"/{empty}/comments"
        self.assertEqual(
            self.member.get(url).json,
            {"success": True, "comments": [], "total": 0, "offset": 0, "limit": 50},
        )
        for query in (
            "limit=0",
            "limit=101",
            "offset=-1",
            "offset=9223372036854775808",
            "offset=latest",
            "offset=1.2",
            "around=0",
            "around=9223372036854775808",
            "around=1&offset=last",
            "q=x",
            "limit=1&limit=2",
            "around=1&around=2",
        ):
            self.assertEqual(self.member.get(url + "?" + query).status_code, 400, query)
        self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})
        for identity in (ids[0], 999999):
            self.assertEqual(
                self.member.get(url + f"?around={identity}").status_code, 404
            )
        self.assertEqual(
            self.member.get(self.base + "/999999/comments").status_code, 404
        )
        self.assertEqual(
            self.admin.get(fixture.tasks_url("Other", task) + "/comments").status_code,
            404,
        )

    def test_current_access_applies_to_every_page_and_anchor(self):
        task, ids = self.seed(3)
        url = self.base + f"/{task}/comments"
        self.assertEqual(self.guest.get(url).status_code, 401)
        fixture.data().patch_project_metadata("Fixture", {"allow_guest_edit": True})
        self.assertEqual(self.guest.get(url + "?limit=1&offset=1").status_code, 200)
        fixture.data().patch_project_metadata("Fixture", {"allow_guest_edit": False})
        self.assertEqual(self.guest.get(url + f"?around={ids[0]}").status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(url + "?limit=1&offset=1").status_code, 403)
        self.assertEqual(self.member.get(url + f"?around={ids[0]}").status_code, 403)

    def test_anchor_and_page_use_same_snapshot_during_concurrent_append(self):
        task, ids = self.seed(3)
        original = TasksRepository.has_comment

        def interleave(repo, task_id, comment_id):
            found = original(repo, task_id, comment_id)
            with fixture.data().connection() as conn:
                conn.execute(
                    "INSERT INTO translator_task_comments(task_id,user_id,body) VALUES (?,1,'Concurrent')",
                    (task,),
                )
            return found

        url = self.base + f"/{task}/comments"
        with patch.object(TasksRepository, "has_comment", interleave):
            page = self.member.get(url + f"?around={ids[0]}").json
        self.assertEqual((page["total"], len(page["comments"])), (3, 3))
        self.assertEqual(self.member.get(url).json["total"], 4)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
