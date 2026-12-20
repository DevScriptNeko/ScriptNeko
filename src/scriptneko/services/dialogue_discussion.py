"""Authorized entry discussion and activity; one commit for comments and mentions."""

from hashlib import sha256
import json
import re
from .edits import Actor, EditError
from .dialogue_queries import bounded_integer
from .discussion_pages import page_query
from scriptneko.text import unicode_text
from scriptneko.domain.mentions import mentioned_account_ids
from .notification_events import notification_changed


class DialogueDiscussion:
    def __init__(self, work, *, notifications_changed=None):
        self.work = work
        self.notifications_changed = notifications_changed

    @staticmethod
    def _authorize(repo, actor, project_id, entry_id=None, *, admin=False):
        if not isinstance(actor, Actor):
            raise EditError("invalid", "Actor required")
        policy = repo.authorize(actor, project_id)
        if admin and not policy["admin"]:
            raise EditError("forbidden", "Administrator required")
        if entry_id is not None:
            if type(entry_id) is not int or not 1 <= entry_id <= (1 << 63) - 1:
                raise EditError("invalid", "Positive entry ID required")
            entry = repo.entry(entry_id)
            if not entry or entry["project_id"] != project_id:
                raise EditError("not_found", "Entry not found in project")
            return entry

    def comments(self, actor, project_id, entry_id, *, query=None):
        options = page_query({} if query is None else query)
        with self.work() as work:
            self._authorize(work.discussion, actor, project_id, entry_id)
            if options["around"] is not None and not work.discussion.has_comment(
                entry_id, options["around"]
            ):
                raise EditError("not_found", "Comment not found in dialogue")
            return {"success": True, **work.discussion.comments(entry_id, **options)}

    def history(self, actor, project_id, entry_id):
        with self.work() as work:
            self._authorize(work.discussion, actor, project_id, entry_id)
            return {"success": True, "history": work.discussion.history(entry_id)}

    def activity(self, actor, project_id, *, limit=30, offset=0):
        try:
            limit = min(bounded_integer(limit, "limit", minimum=1), 200)
            offset = bounded_integer(offset, "offset")
        except ValueError as error:
            raise EditError("invalid", str(error)) from error
        with self.work() as work:
            self._authorize(work.discussion, actor, project_id, admin=True)
            rows, total = work.discussion.activity(project_id, limit, offset)
            return {"success": True, "edits": rows, "total": total}

    def add(self, actor, project_id, entry_id, values):
        if not isinstance(values, dict) or set(values) != {"text", "operation_id"}:
            raise EditError("invalid", "text and operation_id required")
        text, operation = values["text"], values["operation_id"]
        if not unicode_text(text) or not text.strip() or len(text) > 10000:
            raise EditError("invalid", "Comment must contain 1–10000 characters")
        if not isinstance(operation, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{16,128}", operation
        ):
            raise EditError(
                "invalid", "operation_id of 16–128 URL-safe characters required"
            )
        text = text.strip()
        fingerprint = sha256(
            json.dumps([project_id, entry_id, text], ensure_ascii=False).encode()
        ).hexdigest()
        with self.work(write=True) as work:
            repo = work.discussion
            entry = self._authorize(repo, actor, project_id, entry_id)
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt["fingerprint"] != fingerprint:
                    raise EditError(
                        "operation_conflict",
                        "operation_id already used for another comment",
                    )
                return {
                    "success": True,
                    "comment_id": receipt["comment_id"],
                    "operation_id": operation,
                }
            identity = repo.add(entry_id, actor.user_id, text)
            # Anonymous guests may comment, but cannot notify other users.
            recipients = set()
            if actor.user_id is not None:
                recipients = mentioned_account_ids(text, repo.recipients(project_id)) - {actor.user_id}
                for user_id in sorted(recipients):
                    repo.notify(user_id, entry, actor.user_id, text[:300])
            repo.record(actor.key, operation, fingerprint, identity)
            work.commit()
        for user_id in sorted(recipients):
            notification_changed(self.notifications_changed, user_id)
        return {"success": True, "comment_id": identity, "operation_id": operation}
