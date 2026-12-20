"""Administrator-managed, revocable project editor capabilities.

Secrets are issued once, never saved in an operation receipt or public projection.
The generation is retained on revocation so stale optimistic writes cannot revive it.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import secrets
import time
from urllib.parse import quote, urlencode
from .edits import EditError
from .guest_policy import link_active, link_record
from .project_admin import authorize_admin_project


def revoked_link():
    return {"generation": secrets.token_hex(16), "token_hash": None, "expires_at": None}


def state(project):
    valid, record = link_record(project.metadata)
    expiry = record["expires_at"] if valid and record else None
    # Cover all authority-changing fields, including password/open-policy resets.
    revision = sha256(json.dumps([
        project.id, project.metadata.get("_guest_link"),
        project.metadata.get("_guest_policy_generation"),
        project.metadata.get("allow_guest_edit", False),
        project.metadata.get("guest_password_hash", ""),
    ], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    try:
        expires_at = (datetime.fromtimestamp(expiry, timezone.utc)
                      .isoformat(timespec="seconds").replace("+00:00", "Z")) if expiry is not None else None
    except (ValueError, OverflowError, OSError):
        expires_at = None
    return dict(success=True, project_id=project.id, enabled=link_active(project.metadata),
                expires_at=expires_at, revision=revision)


def validate(body, *, create=False):
    expected = {"revision", "expires_in_days"} if create else {"revision"}
    if (not isinstance(body, dict) or set(body) != expected
            or not isinstance(body["revision"], str)
            or not re.fullmatch("[a-f0-9]{64}", body["revision"])):
        raise EditError("invalid", "Current revision and supported link fields required")
    if create and (type(body["expires_in_days"]) is not int or body["expires_in_days"] not in {7, 30, 90}):
        raise EditError("invalid", "Link lifetime must be 7, 30 or 90 days")


class GuestLink:
    def __init__(self, work):
        self.work = work

    def read(self, actor, project_id):
        with self.work() as work:
            return state(authorize_admin_project(work, actor, project_id))

    def create(self, actor, project_id, body):
        validate(body, create=True)
        with self.work(write=True) as work:
            project = authorize_admin_project(work, actor, project_id)
            if project.metadata.get("status") == "draft":
                raise EditError("conflict", "Finalize the project before creating a guest link")
            if body["revision"] != state(project)["revision"]:
                raise EditError("conflict", "Guest link changed; reload before rotating")
            token = secrets.token_urlsafe(32)
            record = {"generation": secrets.token_hex(16),
                      "token_hash": sha256(token.encode("ascii")).hexdigest(),
                      "expires_at": int(time.time()) + body["expires_in_days"] * 86400}
            changes = {"_guest_link": record}
            policy_generation = project.metadata.get("_guest_policy_generation")
            if "_guest_policy_generation" in project.metadata and (
                    not isinstance(policy_generation, str) or not re.fullmatch("[a-f0-9]{32}", policy_generation)):
                changes["_guest_policy_generation"] = secrets.token_hex(16)
            # Creating a capability cannot leave an existing folder-only bypass.
            if project.metadata.get("allow_guest_edit") is True and not project.metadata.get("guest_password_hash"):
                changes.update(allow_guest_edit=False, _guest_policy_generation=secrets.token_hex(16))
            updated = work.projects.patch(project_id, changes)
            work.commit()
        return state(updated) | {"token": token, "entry_path":
            "/editor/" + quote(updated.folder, safe="") + "/access?" + urlencode({"project_id": updated.id})}

    def revoke(self, actor, project_id, body):
        validate(body)
        with self.work(write=True) as work:
            project = authorize_admin_project(work, actor, project_id)
            if body["revision"] != state(project)["revision"]:
                raise EditError("conflict", "Guest link changed; reload before revoking")
            updated = work.projects.patch(project_id, {"_guest_link": revoked_link()})
            work.commit()
            return state(updated)
