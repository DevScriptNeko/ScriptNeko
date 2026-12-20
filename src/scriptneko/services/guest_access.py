"""Atomic administrator policy changes; password work happens outside SQLite."""

from hashlib import sha256
import json
import re
import secrets
from .edits import EditError
from .project_admin import authorize_admin_project
from .guest_link import revoked_link
from .password_policy import validate_new_password

FIELDS = ("allow_guest_edit", "download_allow_user", "download_allow_guest")


def state(project):
    values = {
        key: bool(project.metadata.get(key, key == "download_allow_user"))
        for key in FIELDS
    }
    encoded = project.metadata.get("guest_password_hash") or ""
    revision = sha256(
        json.dumps([project.id, values, encoded,
                    project.metadata.get("_guest_policy_generation"),
                    project.metadata.get("_guest_link")], sort_keys=True).encode()
    ).hexdigest()
    return dict(
        success=True,
        project_id=project.id,
        **values,
        has_password=bool(encoded),
        revision=revision,
    )


class GuestAccess:
    def __init__(self, work, hash_password, check_password):
        self.work, self.hash_password, self.check_password = (
            work,
            hash_password,
            check_password,
        )

    def read(self, actor, project_id):
        with self.work() as work:
            return state(authorize_admin_project(work, actor, project_id))

    def update(self, actor, project_id, body):
        if (
            not isinstance(body, dict)
            or set(body) - {*FIELDS, "password", "revision"}
            or not {*FIELDS, "revision"} <= set(body)
        ):
            raise EditError(
                "invalid",
                "All policy flags and revision required; password is optional",
            )
        if (
            any(type(body[key]) is not bool for key in FIELDS)
            or not isinstance(body["revision"], str)
            or not re.fullmatch("[a-f0-9]{64}", body["revision"])
        ):
            raise EditError(
                "invalid", "Boolean policy flags and valid revision required"
            )
        password = body.get("password")
        if "password" in body:
            # Empty text is an explicit clear command; all other passwords use
            # exactly the same policy and hashing input as account credentials.
            if password != "":
                try:
                    validate_new_password(password)
                except ValueError as error:
                    raise EditError("invalid", str(error)) from error
        desired = {key: body[key] for key in FIELDS}
        if password:
            desired["allow_guest_edit"] = True
        with self.work() as work:
            project = authorize_admin_project(work, actor, project_id)
            before = state(project)
            encoded = project.metadata.get("guest_password_hash") or ""
        # Verify a repeated desired password before hashing. A lost acknowledgement
        # can be replayed without changing its salt and revoking guest sessions again.
        same_password = (
            password is None
            or (not password and not encoded)
            or bool(password and encoded and self.check_password(encoded, password))
        )
        new_hash = (
            encoded
            if same_password
            else (self.hash_password(password) if password else "")
        )
        with self.work(write=True) as work:
            current = authorize_admin_project(work, actor, project_id)
            now = state(current)
            if now["revision"] != before["revision"]:
                raise EditError(
                    "conflict", "Access policy changed; reload before saving"
                )
            if same_password and all(now[key] == desired[key] for key in FIELDS):
                return now
            if body["revision"] != now["revision"]:
                raise EditError(
                    "conflict", "Access policy changed; reload before saving"
                )
            changes = desired | (
                {"guest_password_hash": new_hash}
                if password is not None and new_hash
                else {}
            )
            if not same_password or now["allow_guest_edit"] != desired["allow_guest_edit"]:
                changes.update(_guest_policy_generation=secrets.token_hex(16))
                if "_guest_link" in current.metadata:
                    changes["_guest_link"] = revoked_link()
            remove = ("guest_password_hash",) if password == "" else ()
            updated = work.projects.patch(project_id, changes, remove=remove)
            work.commit()
            return state(updated)
