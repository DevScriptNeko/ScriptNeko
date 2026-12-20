"""Personal notification reads and monotonic read-state commands."""

from hashlib import sha256
import json
from .projects import ProjectsService, ProjectError
from .notification_events import notification_changed


class Notifications:
    def __init__(self, work, tokens, *, changed=None):
        self.work, self.tokens, self.changed = work, tokens, changed

    @staticmethod
    def scope(work, actor_id):
        user = ProjectsService._actor(work.projects, actor_id)
        projects = work.notifications.projects(user)
        digest = sha256(
            json.dumps(
                [actor_id, user["role"], projects,
                 work.notifications.scope_modules(user, projects)], separators=(",", ":")
            ).encode()
        ).hexdigest()
        return user, digest

    def read(self, actor_id, *, cursor=None):
        if cursor is not None and (not isinstance(cursor, str) or not 1 <= len(cursor) <= 2048):
            raise ProjectError("invalid", "Notification page cursor required")
        with self.work() as work:
            user, scope = self.scope(work, actor_id)
            summary = work.notifications.summary(user)
            through_id, before = summary["through_id"], None
            if cursor is not None:
                page = self.tokens.open(cursor)
                if (not isinstance(page, dict) or set(page) != {"actor_id", "scope", "through_id", "before"}
                    or type(page["actor_id"]) is not int or page["actor_id"] != actor_id
                    or type(page["through_id"]) is not int or not 1 <= page["through_id"] <= (1 << 53) - 1
                    or not isinstance(page["scope"], str) or not isinstance(page["before"], dict)
                    or set(page["before"]) != {"id", "created_at"}
                    or type(page["before"]["id"]) is not int or not 1 <= page["before"]["id"] <= page["through_id"]
                    or not isinstance(page["before"]["created_at"], str)
                    or not 1 <= len(page["before"]["created_at"]) <= 128):
                    raise ProjectError("invalid", "Invalid notification page cursor")
                if page["scope"] != scope:
                    raise ProjectError("conflict", "Project access changed; reload notifications")
                through_id, before = page["through_id"], page["before"]
            rows, more = work.notifications.latest(user, through_id=through_id, before=before)
            token = self.tokens.seal(
                dict(actor_id=actor_id, scope=scope, through_id=through_id)
            )
            next_cursor = self.tokens.seal(dict(actor_id=actor_id, scope=scope, through_id=through_id,
                before={"id": rows[-1]["id"], "created_at": rows[-1]["created_at"]})) if more else None
            return dict(
                success=True,
                notifications=rows,
                unread=summary["unread"],
                snapshot=token,
                next_cursor=next_cursor,
            )

    def mark(self, actor_id, notification_id, body):
        if type(notification_id) is not int or not 0 < notification_id <= (1 << 53) - 1:
            raise ProjectError("invalid", "Positive safe notification ID required")
        if (
            not isinstance(body, dict)
            or set(body) != {"read"}
            or body["read"] is not True
        ):
            raise ProjectError("invalid", "Expected read: true")
        with self.work(write=True) as work:
            user = ProjectsService._actor(work.projects, actor_id)
            if not work.notifications.get(user, notification_id):
                raise ProjectError("not_found", "Notification not found")
            work.notifications.mark(user, notification_id)
            work.commit()
        notification_changed(self.changed, actor_id)
        return dict(success=True)

    def mark_all(self, actor_id, body):
        if (
            not isinstance(body, dict)
            or set(body) != {"snapshot"}
            or not isinstance(body["snapshot"], str)
            or not 1 <= len(body["snapshot"]) <= 2048
        ):
            raise ProjectError("invalid", "Read snapshot required")
        with self.work(write=True) as work:
            user, scope = self.scope(work, actor_id)
            snapshot = self.tokens.open(body["snapshot"])
            if (
                not isinstance(snapshot, dict)
                or set(snapshot) != {"actor_id", "scope", "through_id"}
                or type(snapshot["actor_id"]) is not int
                or snapshot["actor_id"] != actor_id
                or type(snapshot["through_id"]) is not int
                or not 0 <= snapshot["through_id"] <= (1 << 53) - 1
                or not isinstance(snapshot["scope"], str)
            ):
                raise ProjectError("invalid", "Invalid notification snapshot")
            if snapshot["scope"] != scope:
                raise ProjectError(
                    "conflict", "Project access changed; reload notifications"
                )
            work.notifications.mark_through(user, snapshot["through_id"])
            work.commit()
        notification_changed(self.changed, actor_id)
        return dict(success=True)
