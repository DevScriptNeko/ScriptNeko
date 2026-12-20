"""Project file collections: current authority, conditional writes and durable retries."""
from hashlib import sha256
import json
import re
from .edits import Actor, EditError


def unicode_text(value):
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


class FileGroups:
    def __init__(self, work):
        self.work = work

    @staticmethod
    def authorize(repo, actor, project_id, *, write=False):
        if not isinstance(actor, Actor) or (
            actor.user_id is not None
            and (type(actor.user_id) is not int or not 0 < actor.user_id < 1 << 63)
        ):
            raise EditError("invalid", "Valid actor required")
        if not all(unicode_text(v) for v in (project_id, actor.guest_key, actor.guest_stamp)) or not project_id:
            raise EditError("invalid", "Project and guest identity must be Unicode")
        if write and actor.user_id is None:
            raise EditError("sign_in_required", "Administrator required")
        policy = repo.authorize(actor, project_id)
        if write and not policy["admin"]:
            raise EditError("forbidden", "Administrator required")

    def read(self, actor, project_id):
        with self.work() as work:
            self.authorize(work.groups, actor, project_id)
            return dict(success=True, groups=work.groups.list(project_id))

    def mutate(self, actor, project_id, action, values, group_id=None):
        if action not in {"create", "update", "delete"}:
            raise EditError("invalid", "Unknown file group operation")
        if action == "create":
            if group_id is not None:
                raise EditError("invalid", "Create does not accept a group ID")
        elif type(group_id) is not int or not 0 < group_id < 1 << 63:
            raise EditError("invalid", "Positive group ID required")
        with self.work(write=True) as work:
            repo = work.groups
            # Authority is checked before receipt replay, in the same write transaction.
            self.authorize(repo, actor, project_id, write=True)
            data, operation = self.values(action, values)
            fingerprint = sha256(json.dumps(
                [project_id, group_id, action, data], sort_keys=True
            ).encode()).hexdigest()
            receipt = repo.receipt(actor.key, operation)
            if receipt:
                if receipt["fingerprint"] != fingerprint:
                    raise EditError("operation_conflict", "Operation ID already used for another request")
                return receipt["result"]
            if action != "create":
                before = repo.get(project_id, group_id)
                if before is None:
                    raise EditError("not_found", "Group not found in project")
                if before["revision"] != data["revision"]:
                    raise EditError("conflict", "File group changed; reload before saving")
            if action == "delete":
                repo.delete(project_id, group_id)
                result = dict(success=True, group_id=group_id)
            else:
                document_ids = repo.register_documents(project_id, data["file_keys"])
                identity = repo.save(project_id, data["name"], document_ids, group_id=group_id)
                result = dict(success=True, group_id=identity, group=repo.get(project_id, identity))
            repo.record(actor.key, operation, fingerprint, result)
            work.commit()
            return result

    @staticmethod
    def values(action, values):
        fields = {"operation_id"}
        if action != "delete":
            fields |= {"name", "file_keys"}
        if action != "create":
            fields.add("revision")
        if not isinstance(values, dict) or set(values) != fields:
            raise EditError("invalid", "All operation fields required; unknown fields are not supported")
        operation = values["operation_id"]
        if not isinstance(operation, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", operation):
            raise EditError("invalid", "Valid operation ID required")
        data = {k: v for k, v in values.items() if k != "operation_id"}
        if action != "create" and (type(data["revision"]) is not int or not 0 <= data["revision"] < (1 << 63) - 1):
            raise EditError("invalid", "Nonnegative revision required")
        if action != "delete":
            name, keys = data["name"], data["file_keys"]
            if not unicode_text(name) or not 0 < len(name.strip()) <= 255 or "\0" in name:
                raise EditError("invalid", "Name must contain 1–255 characters without NUL")
            if not isinstance(keys, list) or len(keys) > 10000 or any(
                not unicode_text(key) or not 0 < len(key) <= 1024
                or any(char in key for char in ("\\", ":", "\0"))
                or any(part in {"", ".", ".."} for part in key.split("/"))
                for key in keys
            ):
                raise EditError("invalid", "Up to 10000 relative file keys of 1–1024 characters required")
            data.update(name=name.strip(), file_keys=list(dict.fromkeys(keys)))
        return data, operation
