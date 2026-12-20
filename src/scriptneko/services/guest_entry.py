"""Guest password/capability gate; password verification holds no transaction."""

from dataclasses import dataclass
from hashlib import sha256
import hmac
import re
from .projects import ProjectError
from .guest_policy import guest_authority, link_active, link_stamp, password_stamp


def guest_grant_key(project_id):
    """Fresh ID-scoped grants never adopt historical folder cookies."""
    return 'guest_project_grant_v1:' + project_id


@dataclass(frozen=True)
class GuestGrant:
    project_id: str
    folder: str
    stamp: str


class GuestEntry:
    def __init__(self, work, check_password, verify_challenges, report):
        self.work = work
        self.check_password = check_password
        self.verify_challenges = verify_challenges
        self.report = report

    @staticmethod
    def validate(body):
        if isinstance(body, dict) and set(body) == {"token"}:
            token = body["token"]
            if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
                raise ProjectError("invalid", "A valid guest link token is required")
            return token, None
        if (
            not isinstance(body, dict)
            or set(body) - {"password", "challenge_tokens"}
            or "password" not in body
        ):
            raise ProjectError(
                "invalid", "Password and optional challenge_tokens required"
            )
        password, tokens = body["password"], body.get("challenge_tokens", {})
        if not isinstance(password, str) or not 1 <= len(password) <= 1024:
            raise ProjectError("invalid", "Password must be text of 1–1024 characters")
        if not isinstance(tokens, dict) or len(tokens) > 32:
            raise ProjectError("invalid", "Supply up to 32 challenge tokens")
        if any(
            not isinstance(key, str)
            or not 1 <= len(key) <= 128
            or not isinstance(value, str)
            or len(value) > 8192
            for key, value in tokens.items()
        ):
            raise ProjectError("invalid", "Invalid challenge token")
        try:
            password.encode("utf-8")
            for key, value in tokens.items():
                key.encode("utf-8")
                value.encode("utf-8")
        except UnicodeError as error:
            raise ProjectError("invalid", "Valid Unicode required") from error
        return password, tokens

    @staticmethod
    def policy(repo, project_id):
        project = repo.get(project_id)
        if not project:
            raise ProjectError("not_found", "Project not found")
        encoded = project.metadata.get("guest_password_hash") or ""
        if not project.metadata.get("allow_guest_edit") or not encoded:
            raise ProjectError(
                "forbidden", "Guest password access is not open for this project"
            )
        return project, encoded

    def unlock(self, project_id, body, remote_ip):
        password, tokens = self.validate(body)
        if tokens is None:
            return self.exchange_link(project_id, password)
        with self.work() as work:
            project, encoded = self.policy(work.projects, project_id)
            verified_stamp = password_stamp(project_id, project.metadata)
        # Plugins may use a remote provider. Do not pin SQLite while waiting.
        try:
            challenges_ok = self.verify_challenges(tokens, remote_ip) is True
            password_ok = challenges_ok and self.check_password(encoded, password)
        except Exception as error:
            self.report("guest_verification_unavailable")
            raise ProjectError(
                "unavailable", "Guest verification unavailable; retry later"
            ) from error
        if not challenges_ok:
            raise ProjectError(
                "forbidden", "Captcha verification failed. Please try again."
            )
        if not password_ok:
            raise ProjectError("unauthenticated", "Incorrect password")
        with self.work() as work:
            current, current_hash = self.policy(work.projects, project_id)
            if current_hash != encoded or password_stamp(project_id, current.metadata) != verified_stamp:
                raise ProjectError(
                    "conflict", "Guest access changed; enter the current password again"
                )
            if guest_authority(project_id, current.metadata, verified_stamp) != "password":
                raise ProjectError("forbidden", "Guest password access is not open for this project")
        # The cookie carries the hash actually checked, never a newer credential.
        # A later rotation invalidates this stamp in every HTTP/socket consumer.
        return GuestGrant(
            project.id, current.folder, verified_stamp
        )

    def exchange_link(self, project_id, token):
        """Verify a strong capability without plugin network work or token receipts."""
        with self.work() as work:
            project = work.projects.get(project_id)
            if not project:
                raise ProjectError("not_found", "Project not found")
            if not link_active(project.metadata):
                raise ProjectError("forbidden", "Guest link unavailable")
            expected = project.metadata["_guest_link"]["token_hash"]
            if not hmac.compare_digest(expected, sha256(token.encode("ascii")).hexdigest()):
                raise ProjectError("unauthenticated", "Guest link unavailable")
            return GuestGrant(project.id, project.folder, link_stamp(project.metadata))

    def page(self, project_id, user_id, stamp):
        with self.work() as work:
            project = work.projects.get(project_id)
            if not project:
                raise ProjectError("not_found", "Project not found")
            opened = bool(project.metadata.get("allow_guest_edit"))
            user = work.projects.user(user_id) if user_id is not None else None
            member = bool(
                user
                and user["is_active"]
                and (
                    user["role"] == "admin" or work.projects.has_access(user_id, project.id)
                )
            )
            unlocked = guest_authority(project.id, project.metadata, stamp)
            password_available = opened and bool(password_stamp(project.id, project.metadata))
            link_available = link_active(project.metadata)
            destination = (
                "editor"
                if member or unlocked
                else "challenge"
                if password_available or link_available
                else "login"
            )
            return {
                "project_id": project.id,
                "folder": project.folder,
                "project_name": project.metadata.get("name", project.folder),
                "destination": destination,
                "password_available": password_available,
                "link_available": link_available,
            }
