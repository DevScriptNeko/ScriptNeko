"""Chat/v1 acceptance with isolated SQLite, sessions and delivery failures."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.chat import ChatWork
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.chat import Chat
from scriptneko.services.edits import Actor


class ChatScenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, "Fixture", 1)
        self.base = fixture.chat_url()
        self.service = self.runtime.chat
        self.project = fixture.project_id()

    def command(self, **body):
        return dict(body, operation_id=uuid4().hex)

    def ok(self, response):
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json["success"])
        return response.json

    def group(self):
        return self.ok(
            self.admin.post(
                self.base + "/groups", json=self.command(name="Review", member_ids=[2])
            )
        )["group_id"]

    def send(self, path="/users/2", body=None):
        return self.ok(
            self.admin.post(
                self.base + path + "/messages", json=body or self.command(body="Hello")
            )
        )["message"]

    def test_send_receipt_concurrent_replay_conflict_and_current_access(self):
        body = self.command(body="Same command")

        def send(_):
            with self.runtime.context():
                return self.service.mutate(
                    Actor(2), self.project, "send", body, 1, "user"
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(send, range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(
            len(self.admin.get(self.base + "/users/2/messages").json["messages"]), 1
        )
        conflict = self.member.post(
            self.base + "/users/1/messages", json=dict(body, body="Different")
        )
        self.assertEqual(
            (conflict.status_code, conflict.json["code"]), (409, "operation_conflict")
        )
        fixture.data().revoke(2, "Fixture")
        self.assertEqual(
            self.member.post(self.base + "/users/1/messages", json=body).status_code,
            403,
        )
        fixture.data().grant(2, "Fixture", 1)
        restored = self.ok(self.member.post(self.base + "/users/1/messages", json=body))
        self.assertEqual(restored, results[0])
        self.assertEqual(
            len(self.admin.get(self.base + "/users/2/messages").json["messages"]), 1
        )
        with connect(self.runtime.paths.database) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM chat_operations").fetchone()[0], 1
            )

    def test_snapshot_read_boundary_is_explicit_monotone_and_conversation_scoped(self):
        for path in ["/users/2", f"/groups/{self.group()}"]:
            first = self.send(path)
            memberpath = "/users/1" if path == "/users/2" else path
            url = self.base + memberpath
            snapshot = self.ok(self.member.get(url + "/messages"))
            self.assertEqual(snapshot["through_id"], first["id"])
            second = self.send(path)
            self.assertEqual(self.member.get("/api/v1/chat/unread").json["count"], 2)
            self.ok(
                self.member.put(
                    url + "/read-state", json={"through_id": snapshot["through_id"]}
                )
            )
            self.assertEqual(self.member.get("/api/v1/chat/unread").json["count"], 1)
            self.ok(
                self.member.put(url + "/read-state", json={"through_id": second["id"]})
            )
            self.ok(
                self.member.put(url + "/read-state", json={"through_id": first["id"]})
            )
            self.assertEqual(self.member.get("/api/v1/chat/unread").json["count"], 0)
            self.assertEqual(
                self.member.put(
                    url + "/read-state", json={"through_id": 999999}
                ).status_code,
                404,
            )
            self.ok(self.member.put(url + "/read-state", json={"through_id": 0}))

    def test_bounded_keyset_history_survives_concurrent_new_messages(self):
        with ChatWork(self.runtime.paths.database, write=True) as work:
            identities = [
                work.chat.send("user", 2, 1, str(i))["id"] for i in range(205)
            ]
            work.commit()
        url = self.base + "/users/1/messages"
        first = self.ok(self.member.get(url + "?limit=200"))
        self.assertEqual([m["id"] for m in first["messages"]], identities[-200:])
        self.send()
        last = self.ok(
            self.member.get(url + f"?before_id={first['next_before']}&limit=200")
        )
        self.assertEqual([m["id"] for m in last["messages"]], identities[:5])
        self.assertIsNone(last["next_before"])
        self.assertEqual(len(self.member.get(url).json["messages"]), 100)
        for query in [
            "limit=201",
            "limit=0",
            "limit=-1",
            "before_id=-1",
            "before_id=1.5",
            "limit=2&limit=3",
            "extra=1",
            "before_id=9007199254740992",
        ]:
            self.assertEqual(self.member.get(url + "?" + query).status_code, 400, query)

    def test_dm_history_is_account_wide_but_project_scope_is_authorized(self):
        self.ok_project = self.admin.post(
            "/api/v1/projects", json={"folder": "Other", "name": "Other"}
        )
        self.assertEqual(self.ok_project.status_code, 201)
        self.send()
        other = fixture.chat_url("Other", "/users/1/messages")
        self.assertEqual(self.member.get(other).status_code, 403)
        fixture.data().grant(2, "Other", 1)
        self.assertEqual(
            self.member.get(other).json["messages"],
            self.member.get(self.base + "/users/1/messages").json["messages"],
        )
        self.assertEqual(self.member.get("/api/v1/chat/unread").json["count"], 1)

    def test_groups_receipts_revision_conflict_and_delete_replay(self):
        create = self.command(name="Review", member_ids=[2])
        result = self.ok(self.admin.post(self.base + "/groups", json=create))
        group = result["group_id"]
        self.assertEqual(
            result, self.ok(self.admin.post(self.base + "/groups", json=create))
        )
        url = self.base + f"/groups/{group}"
        update = self.command(name="New", member_ids=[], expected_revision=0)
        saved = self.ok(self.admin.patch(url, json=update))
        self.assertEqual(saved["group"]["revision"], 1)
        self.assertEqual([m["id"] for m in saved["group"]["members"]], [1])
        self.assertEqual(saved, self.ok(self.admin.patch(url, json=update)))
        self.assertEqual(
            self.admin.patch(
                url, json=dict(update, operation_id=uuid4().hex)
            ).status_code,
            409,
        )
        self.assertEqual(self.member.get(url + "/messages").status_code, 403)
        self.assertEqual(self.member.patch(url, json=update).status_code, 403)
        remove = self.command(expected_revision=1)
        deleted = self.ok(self.admin.delete(url, json=remove))
        self.assertEqual(deleted, self.ok(self.admin.delete(url, json=remove)))
        self.assertEqual(self.admin.get(url + "/messages").status_code, 404)
        self.assertEqual(self.admin.get(self.base + "/groups").json["groups"], [])

    def test_group_send_receipt_does_not_bypass_removed_membership(self):
        group = self.group()
        url = self.base + f"/groups/{group}"
        body = self.command(body="Sent before removal")
        self.ok(self.member.post(url + "/messages", json=body))
        self.ok(
            self.admin.patch(
                url,
                json=self.command(name="Review", member_ids=[], expected_revision=0),
            )
        )
        self.assertEqual(
            self.member.post(url + "/messages", json=body).status_code, 403
        )

    def test_commit_atomicity_and_outbox_retry_after_restart(self):
        emitted = []
        errors = []
        broken = Chat(
            partial(ChatWork, self.runtime.paths.database),
            lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")),
            lambda _: False,
            errors.append,
            clock=lambda: 100,
        )
        body = self.command(body="Durable")
        first = broken.mutate(Actor(1), self.project, "send", body, 2, "user")
        self.assertIn("chat_delivery_failed", errors)
        with connect(self.runtime.paths.database) as conn:
            self.assertEqual(
                tuple(
                    conn.execute(
                        "SELECT attempts,next_attempt FROM chat_outbox"
                    ).fetchone()
                ),
                (1, 130),
            )
        restarted = Chat(
            partial(ChatWork, self.runtime.paths.database),
            lambda *a, **kw: emitted.append((a, kw)),
            lambda _: False,
            errors.append,
            clock=lambda: 131,
        )
        self.assertEqual(
            restarted.mutate(Actor(1), self.project, "send", body, 2, "user"), first
        )
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0][0][0:2], (2, "chat_message"))
        with connect(self.runtime.paths.database) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM chat_outbox").fetchone()[0], 0
            )
        from scriptneko.adapters.persistence.chat import ChatRepository

        with patch.object(
            ChatRepository, "record", side_effect=RuntimeError("interrupted commit")
        ):
            with self.assertRaises(RuntimeError):
                restarted.mutate(
                    Actor(1),
                    self.project,
                    "send",
                    self.command(body="Must roll back"),
                    2,
                    "user",
                )
        self.assertEqual(
            [
                m["body"]
                for m in self.member.get(self.base + "/users/1/messages").json[
                    "messages"
                ]
            ],
            ["Durable"],
        )

    def test_queued_delivery_and_existing_socket_recheck_membership(self):
        group = self.group()
        url = self.base + f"/groups/{group}"
        socket = self.runtime.socketio.test_client(
            self.app, flask_test_client=self.member
        )
        self.addCleanup(socket.disconnect)
        socket.get_received()
        with patch.object(self.service, "drain"):
            message = self.send(f"/groups/{group}")
            self.ok(
                self.admin.patch(
                    url,
                    json=self.command(
                        name="Review", member_ids=[], expected_revision=0
                    ),
                )
            )
        self.service.tick()
        events = socket.get_received()
        self.assertNotIn("chat_group_message", [e["name"] for e in events])
        self.assertIn("chat_group_removed", [e["name"] for e in events])
        # The delivery facade must recheck membership even after the outbox's read.
        self.runtime.presence.emit(
            "chat_group_message",
            {"group_id": group, "message": message},
            project_id=self.project,
            user_id=2,
        )
        self.assertNotIn(
            "chat_group_message", [e["name"] for e in socket.get_received()]
        )

    def test_admin_nonmember_explicit_history_and_automatic_delivery_differ(self):
        group = self.group()
        with connect(self.runtime.paths.database) as conn:
            conn.execute(
                "DELETE FROM translator_chat_group_members WHERE group_id=? AND user_id=1",
                (group,),
            )
        socket = self.runtime.socketio.test_client(
            self.app, flask_test_client=self.admin
        )
        self.addCleanup(socket.disconnect)
        socket.get_received()
        self.ok(
            self.member.post(
                self.base + f"/groups/{group}/messages",
                json=self.command(body="Member message"),
            )
        )
        self.assertNotIn(
            "chat_group_message", [e["name"] for e in socket.get_received()]
        )
        self.assertEqual(self.admin.get("/api/v1/chat/unread").json["count"], 0)
        self.assertEqual(self.admin.get(self.base + "/contacts").json["groups"], [])
        self.assertEqual(
            len(
                self.ok(self.admin.get(self.base + f"/groups/{group}/messages"))[
                    "messages"
                ]
            ),
            1,
        )
        self.assertEqual(
            len(self.ok(self.admin.get(self.base + "/groups"))["groups"]), 1
        )

    def test_guest_unlock_never_grants_anonymous_chat(self):
        fixture.set_guest_policy("Fixture", allow_guest_edit=True)
        guest = self.app.test_client()
        self.assertEqual(guest.get(self.base + "/contacts").status_code, 403)
        self.assertEqual(
            guest.post(
                self.base + "/users/1/messages", json=self.command(body="No account")
            ).status_code,
            403,
        )
        self.assertEqual(guest.get("/api/v1/chat/unread").status_code, 401)
        self.assertEqual(self.member.get(self.base + "/groups").status_code, 403)

    def test_delivery_revocation_drops_queued_message_without_deleting_history(self):
        with patch.object(self.service, "drain"):
            self.send()
        fixture.data().revoke(2, "Fixture")
        emitted = []
        replay = Chat(
            partial(ChatWork, self.runtime.paths.database),
            lambda *a, **kw: emitted.append(a),
            lambda _: False,
            lambda _: None,
        )
        replay.tick()
        self.assertEqual(emitted, [])
        with connect(self.runtime.paths.database) as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM chat_outbox").fetchone()[0], 0
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM translator_chat_messages"
                ).fetchone()[0],
                1,
            )

    def test_openapi_responses_and_redacted_support_counters(self):
        import json
        from jsonschema import Draft202012Validator
        from scriptneko.adapters.diagnostics import report

        schemas = json.loads(
            (fixture.ROOT / "schemas/chat.openapi.json").read_text(encoding="utf-8")
        )["components"]["schemas"]
        for schema in schemas.values():
            Draft202012Validator.check_schema(schema)
        validate = lambda name, result: Draft202012Validator({
            '$ref': '#/components/schemas/' + name, 'components': {'schemas': schemas}
        }).validate(
            result
        )
        create = self.ok(
            self.admin.post(
                self.base + "/groups",
                json=self.command(name="Contract", member_ids=[2]),
            )
        )
        validate("GroupResult", create)
        validate("Groups", self.ok(self.admin.get(self.base + "/groups")))
        validate("Contacts", self.ok(self.member.get(self.base + "/contacts")))
        body = self.command(body="PRIVATE synthetic message")
        validate("Send", body)
        with patch.object(self.service, "drain"):
            sent = self.ok(self.admin.post(self.base + "/users/2/messages", json=body))
        validate("SendResult", sent)
        validate("Contacts", self.ok(self.member.get(self.base + "/contacts")))
        validate("Thread", self.ok(self.member.get(self.base + "/users/1/messages")))
        validate("Unread", self.ok(self.member.get("/api/v1/chat/unread")))
        validate(
            "ReadResult",
            self.ok(
                self.member.put(
                    self.base + "/users/1/read-state",
                    json={"through_id": sent["message"]["id"]},
                )
            ),
        )
        validate(
            "DeleteResult",
            self.ok(
                self.admin.delete(
                    self.base + f"/groups/{create['group_id']}",
                    json=self.command(expected_revision=0),
                )
            ),
        )
        validate(
            "Failure", self.admin.get(self.base + "/users/2/messages?limit=0").json
        )
        diagnostics = report(self.runtime.paths.root, self.runtime)
        self.assertEqual(
            set(diagnostics["chat"]), {"pending_events", "delivery_errors"}
        )
        self.assertNotIn("PRIVATE", json.dumps(diagnostics))

    def test_existing_inactive_members_can_be_retained_or_removed_but_not_readded(self):
        group = self.group()
        url = self.base + f"/groups/{group}"
        with connect(self.runtime.paths.database) as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
        retained = self.ok(
            self.admin.patch(
                url,
                json=self.command(
                    name="Rename remains possible",
                    member_ids=[1, 2],
                    expected_revision=0,
                ),
            )
        )
        self.assertEqual({m["id"] for m in retained["group"]["members"]}, {1, 2})
        removed = self.ok(
            self.admin.patch(
                url,
                json=self.command(
                    name="Remove inactive", member_ids=[1], expected_revision=1
                ),
            )
        )
        self.assertEqual([m["id"] for m in removed["group"]["members"]], [1])
        self.assertEqual(
            self.admin.patch(
                url,
                json=self.command(
                    name="Cannot re-add", member_ids=[1, 2], expected_revision=2
                ),
            ).status_code,
            400,
        )

    def test_validation_inactive_accounts_and_removed_routes(self):
        url = self.base + "/users/2/messages"
        for body in [
            None,
            {},
            self.command(body=""),
            self.command(body="x" * 2001),
            self.command(body="\ud800"),
            dict(self.command(body="hello"), extra=1),
        ]:
            self.assertEqual(
                self.admin.post(url, json=body).status_code, 400, repr(body)
            )
        for ids in [[True], [2, 2], [999999], ["2"]]:
            self.assertEqual(
                self.admin.post(
                    self.base + "/groups",
                    json=self.command(name="Invalid", member_ids=ids),
                ).status_code,
                400,
            )
        with connect(self.runtime.paths.database) as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
        self.assertEqual(
            self.admin.post(url, json=self.command(body="Disabled")).status_code, 403
        )
        self.assertEqual(self.admin.get(self.base + "/contacts").json["users"], [])
        for method, path in [
            ("GET", "users"),
            ("GET", "thread/2"),
            ("POST", "send"),
            ("POST", "read/2"),
            ("GET", "groups"),
            ("POST", "groups"),
            ("DELETE", "groups/1"),
            ("POST", "groups/1/members"),
            ("GET", "group_thread/1"),
            ("POST", "group_send"),
            ("POST", "group_read/1"),
        ]:
            self.assertEqual(
                self.admin.open(
                    "/editor/Fixture/api/chat/" + path, method=method, json={}
                ).status_code,
                404,
            )
        self.assertEqual(self.admin.get("/editor/api/chat/unread").status_code, 404)
        guest = self.app.test_client()
        self.assertEqual(guest.get("/api/v1/chat/unread").status_code, 401)


class LocalChatTests(ChatScenarios, fixture.AppTestCase):
    profile = "local"


class TeamChatTests(ChatScenarios, fixture.AppTestCase):
    profile = "team"
