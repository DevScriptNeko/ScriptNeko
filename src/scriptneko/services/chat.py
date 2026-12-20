"""Chat use cases: scoped authority, receipts, conditional groups and explicit reads."""

from hashlib import sha256
import json
import re
import time
from .edits import EditError, EditService
from scriptneko.text import unicode_text


def identity(value, *, zero=False):
    if type(value) is not int or not (0 if zero else 1) <= value < 1 << 53:
        raise EditError("invalid", "Safe integer ID required")
    return value


def text(value, limit):
    if not unicode_text(value) or not value.strip() or len(value) > limit:
        raise EditError("invalid", f"Nonempty text up to {limit} characters required")
    return value.strip()


class Chat:
    def __init__(self, work, emit, online, report, clock=time.time):
        self.work, self.emit, self.online, self.report, self.clock = (
            work,
            emit,
            online,
            report,
            clock,
        )

    @staticmethod
    def authorize(repo, actor, project):
        EditService.validate_actor(actor)
        if actor.user_id is None:
            raise EditError("sign_in_required", "Sign in required for chat")
        text(project, 1024)
        return repo.authorize(actor, project)

    @staticmethod
    def conversation(repo, policy, actor, kind, target):
        identity(target)
        if kind == "group":
            group = repo.group(policy["project_id"], target)
            if not policy["admin"] and actor.user_id not in {
                m["id"] for m in repo.members(target)
            }:
                raise EditError("forbidden", "Group membership required")
            return group
        if kind != "user" or target not in {
            u["id"] for u in repo.contacts(policy["project_id"], actor.user_id)
        }:
            raise EditError("forbidden", "Recipient unavailable in project")

    def unread(self, actor):
        EditService.validate_actor(actor)
        if actor.user_id is None:
            raise EditError("sign_in_required", "Sign in required for chat")
        with self.work() as work:
            return {"success": True, "count": work.chat.unread(actor.user_id)}

    def contacts(self, actor, project):
        with self.work() as work:
            repo = work.chat
            policy = self.authorize(repo, actor, project)
            unread = repo.unread_by_sender(actor.user_id)
            user_previews = repo.direct_message_previews(policy["project_id"], actor.user_id)
            users = [
                u | {"unread": unread.get(u["id"], 0), "last_message": user_previews[u["id"]]}
                for u in repo.contacts(policy["project_id"], actor.user_id)
            ]
            groups = [
                {key: g[key] for key in ("id", "name", "revision")}
                | {"unread": g['unread'], "last_message": g['last_message']}
                for g in repo.groups(policy["project_id"], actor.user_id)
            ]
        for user in users:
            user["online"] = bool(self.online(user["id"]))
        users.sort(
            key=lambda user: (-user["unread"], user["username"].casefold(), user["id"])
        )
        return {"success": True, "users": users, "groups": groups}

    def groups(self, actor, project):
        with self.work() as work:
            policy = self.authorize(work.chat, actor, project)
            if not policy["admin"]:
                raise EditError("role_forbidden", "Administrator required")
            return {"success": True, "groups": work.chat.groups(policy["project_id"])}

    def thread(self, actor, project, kind, target, before=0, limit=100):
        identity(before, zero=True)
        if type(limit) is not int or not 1 <= limit <= 200:
            raise EditError("invalid", "Limit must be 1–200")
        with self.work() as work:
            repo = work.chat
            policy = self.authorize(repo, actor, project)
            self.conversation(repo, policy, actor, kind, target)
            rows = repo.thread(kind, target, actor.user_id, before, limit)
        more = len(rows) > limit
        rows = rows[:limit]
        return {
            "success": True,
            "me": actor.user_id,
            "messages": list(reversed(rows)),
            "next_before": rows[-1]["id"] if more else None,
            "through_id": rows[0]["id"] if rows else 0,
        }

    def mark(self, actor, project, kind, target, body):
        if not isinstance(body, dict) or set(body) != {"through_id"}:
            raise EditError("invalid", "through_id required")
        through = identity(body["through_id"], zero=True)
        with self.work(write=True) as work:
            repo = work.chat
            policy = self.authorize(repo, actor, project)
            self.conversation(repo, policy, actor, kind, target)
            repo.mark(kind, target, actor.user_id, through)
            work.commit()
        return {"success": True, "through_id": through}

    def mutate(self, actor, project, action, body, target=None, kind=None):
        fields = {
            "send": {"body", "operation_id"},
            "create": {"name", "member_ids", "operation_id"},
            "update": {"name", "member_ids", "expected_revision", "operation_id"},
            "delete": {"expected_revision", "operation_id"},
        }
        if (
            action not in fields
            or not isinstance(body, dict)
            or set(body) != fields[action]
        ):
            raise EditError("invalid", "Expected exact chat command fields")
        operation = body["operation_id"]
        if not isinstance(operation, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{16,128}", operation
        ):
            raise EditError(
                "invalid", "operation_id of 16–128 URL-safe characters required"
            )
        data = {k: v for k, v in body.items() if k != "operation_id"}
        if action == "send":
            data["body"] = text(data["body"], 2000)
        if action in {"create", "update"}:
            data["name"] = text(data["name"], 200)
            if (
                not isinstance(data["member_ids"], list)
                or len(data["member_ids"]) > 500
            ):
                raise EditError("invalid", "Supply up to 500 member IDs")
            members = [identity(value) for value in data["member_ids"]]
            if len(set(members)) != len(members):
                raise EditError("invalid", "Duplicate member ID")
            data["member_ids"] = sorted(members)
        if action in {"update", "delete"}:
            identity(data["expected_revision"], zero=True)
        if target is not None:
            identity(target)
        fingerprint = sha256(
            json.dumps(
                [project, action, kind, target, data],
                sort_keys=True,
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        with self.work(write=True) as work:
            repo = work.chat
            policy = self.authorize(repo, actor, project)
            if action == "send":
                self.conversation(repo, policy, actor, kind, target)
            elif not policy["admin"]:
                raise EditError("role_forbidden", "Administrator required")
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt["fingerprint"] != fingerprint:
                    raise EditError(
                        "operation_conflict",
                        "Operation already used for another command",
                    )
                result = json.loads(receipt["result"])
            else:
                result = {"success": True, "operation_id": operation}
                if action == "send":
                    message = repo.send(kind, target, actor.user_id, data["body"])
                    result["message"] = message
                    recipients = (
                        [target]
                        if kind == "user"
                        else [m["id"] for m in repo.members(target)]
                    )
                    payload = {
                        "message": message,
                        "from_user_id": actor.user_id,
                        "from_username": policy["user"]["username"],
                    }
                    if kind == "group":
                        payload["group_id"] = target
                    for recipient in recipients:
                        if recipient != actor.user_id:
                            repo.event(
                                project,
                                recipient,
                                "chat_group_message"
                                if kind == "group"
                                else "chat_message",
                                payload,
                            )
                else:
                    group = (
                        None
                        if action == "create"
                        else repo.group(policy["project_id"], target)
                    )
                    if group and group["revision"] != data["expected_revision"]:
                        raise EditError(
                            "conflict", "Group changed; reload before saving"
                        )
                    before = {m["id"] for m in repo.members(target)} if group else set()
                    if action == "delete":
                        repo.delete_group(project, target)
                        result["group_id"] = target
                        for uid in before:
                            repo.event(
                                project, uid, "chat_group_removed", {"id": target}
                            )
                    else:
                        allowed = {u["id"] for u in repo.contacts(policy["project_id"])}
                        # Existing membership may survive a revoked grant/inactive account.
                        # Retention must not block a rename; delivery still checks current ACL.
                        if set(data["member_ids"]) - allowed - before:
                            raise EditError(
                                "invalid", "Member is not an active project participant"
                            )
                        after = set(data["member_ids"])
                        creator = group["created_by"] if group else actor.user_id
                        if creator is not None:
                            after.add(creator)
                        saved = repo.save_group(
                            policy["project_id"],
                            actor.user_id,
                            target,
                            data["name"],
                            sorted(after),
                        )
                        result.update(group_id=saved["id"], group=saved)
                        for uid in before - after:
                            repo.event(
                                project, uid, "chat_group_removed", {"id": saved["id"]}
                            )
                        for uid in after:
                            event = (
                                "chat_group_created"
                                if uid not in before
                                else "chat_group_renamed"
                            )
                            repo.event(
                                project,
                                uid,
                                event,
                                {
                                    "id": saved["id"],
                                    "name": saved["name"],
                                    "revision": saved["revision"],
                                    "unread": 0,
                                },
                            )
                repo.record(actor.key, operation, fingerprint, result)
                work.commit()
        self.drain()
        return result

    def delivery_allowed(self, user_id, project_id, event, payload):
        with self.work() as work:
            try:
                return work.chat.delivery(project_id, user_id, event, payload)
            except EditError:
                return False

    def drain(self):
        try:
            self.tick()
        except Exception:
            self.report("chat_outbox_unavailable")

    def tick(self):
        now = self.clock()
        with self.work() as work:
            pending = work.chat.pending(now)
        for item in pending:
            failed = False
            try:
                payload = json.loads(item["payload"])
                with self.work() as work:
                    try:
                        allowed = work.chat.delivery(
                            item["project_id"],
                            item["recipient_id"],
                            item["event"],
                            payload,
                        )
                    except EditError:
                        allowed = False
                if allowed:
                    self.emit(
                        item["recipient_id"], item["event"], payload, project_id=item['project_id']
                    )
            except Exception:
                failed = True
                self.report("chat_delivery_failed")
            with self.work(write=True) as work:
                work.chat.delivered(item["id"], now, failed)
                work.commit()
