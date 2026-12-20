"""Member review discussion, preserving historical document/unit namespaces."""

from hashlib import sha256
import json
import re
from .edits import Actor, EditError
from .discussion_pages import page_query


def valid_text(value):
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def positive_id(value):
    return type(value) is int and 0 < value <= (1 << 63) - 1


class ReviewDiscussion:
    def __init__(self, work):
        self.work = work

    @staticmethod
    def authorize(repo, actor, project_id, document_id, entry_id):
        if not isinstance(actor, Actor) or (
            actor.user_id is not None and not positive_id(actor.user_id)
        ):
            raise EditError("invalid", "Valid actor required")
        if not all(
            valid_text(v) and v for v in (project_id, document_id)
        ) or not positive_id(entry_id):
            raise EditError(
                "invalid", "Project, document and positive entry ID required"
            )
        policy = repo.authorize(actor, project_id)
        entry = repo.entry(entry_id)
        if (
            not entry
            or entry["project_id"] != project_id
            or entry["document_id"] != document_id
        ):
            raise EditError("not_found", "Entry not found in document")
        return entry, policy

    def comments(self, actor, project_id, document_id, entry_id, *, query=None):
        options = page_query({} if query is None else query)
        with self.work() as work:
            repo = work.review
            entry, policy = self.authorize(
                repo, actor, project_id, document_id, entry_id
            )
            if options["around"] is not None:
                anchor = repo.comment(options["around"])
                if (
                    not anchor
                    or anchor["kind"] != "review"
                    or (anchor["document_id"], anchor["unit_id"]) != repo.key(entry)
                ):
                    raise EditError("not_found", "Comment not found in entry")
            page = repo.comments(entry, **options)
            for row in page["comments"]:
                author = row.pop("user_id")
                row["can_delete"] = policy["admin"] or author == actor.user_id
            return {"success": True, **page}

    def history(self, actor, project_id, document_id, entry_id):
        with self.work() as work:
            entry, _ = self.authorize(
                work.review, actor, project_id, document_id, entry_id
            )
            return {"success": True, "history": work.review.history(entry)}

    def add(self, actor, project_id, document_id, entry_id, values):
        if not isinstance(values, dict) or set(values) != {"text", "operation_id"}:
            raise EditError("invalid", "text and operation_id required")
        text, operation = values["text"], values["operation_id"]
        if not valid_text(text) or not text.strip() or len(text) > 10000:
            raise EditError(
                "invalid", "Comment must contain 1–10000 Unicode characters"
            )
        if not isinstance(operation, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{16,128}", operation
        ):
            raise EditError(
                "invalid", "operation_id of 16–128 URL-safe characters required"
            )
        text = text.strip()
        with self.work(write=True) as work:
            repo = work.review
            entry, _ = self.authorize(repo, actor, project_id, document_id, entry_id)
            fingerprint = sha256(
                json.dumps(
                    ["review", project_id, document_id, entry_id, text],
                    ensure_ascii=True,
                ).encode()
            ).hexdigest()
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt["fingerprint"] != fingerprint:
                    raise EditError(
                        "operation_conflict",
                        "operation_id already used for another comment",
                    )
                identity = receipt["comment_id"]
            else:
                identity = repo.add(entry, actor.user_id, text)
                repo.record(actor.key, operation, fingerprint, identity)
                work.commit()
            return {"success": True, "comment_id": identity, "operation_id": operation}

    def delete(self, actor, project_id, document_id, entry_id, comment_id):
        if not positive_id(comment_id):
            raise EditError("invalid", "Positive comment ID required")
        with self.work(write=True) as work:
            repo = work.review
            entry, policy = self.authorize(
                repo, actor, project_id, document_id, entry_id
            )
            row = repo.comment(comment_id)
            if row:
                if row["kind"] != "review" or (
                    row["document_id"], row["unit_id"]
                ) != repo.key(entry):
                    raise EditError("not_found", "Comment not found in entry")
                if not policy["admin"] and row["user_id"] != actor.user_id:
                    raise EditError(
                        "forbidden", "Comment author or administrator required"
                    )
                repo.delete(comment_id)
                work.commit()
            # IDs are AUTOINCREMENT; an uncertain DELETE cannot remove a later comment.
            return {"success": True}
