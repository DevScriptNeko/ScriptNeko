"""Current account and conditional credential replacement without HTTP or storage."""

import hmac
from typing import Callable, Protocol
from .accounts import AccountError, AccountsService


class Credentials(Protocol):
    def get(self, user_id: int) -> dict | None: ...
    def active_session(self, token, uid, stamp) -> bool: ...
    def replace(self, user_id: int, previous_hash: str, password_hash: str) -> bool: ...


class CredentialsWork(Protocol):
    credentials: Credentials

    def __enter__(self) -> "CredentialsWork": ...
    def __exit__(self, *args): ...
    def commit(self) -> None: ...


class SelfAccount:
    def __init__(
        self,
        work: Callable[..., CredentialsWork],
        verify_password,
        hash_password,
        stamp,
    ):
        self.work, self.verify_password, self.hash_password, self.stamp = (
            work,
            verify_password,
            hash_password,
            stamp,
        )

    def authorize_credentials(self, repository, user_id, stamp, session_id):
        user = repository.get(user_id) if type(user_id) is int else None
        if (
            not user
            or not user["is_active"]
            or user["role"] not in {"admin", "translator"}
            or not isinstance(stamp, str)
            or not stamp.isascii()
            or not hmac.compare_digest(stamp, self.stamp(user))
            or not repository.active_session(session_id, user_id, stamp)
        ):
            raise AccountError("unauthenticated", "Session expired; sign in again")
        return user

    def read(self, user_id, stamp, session_id):
        with self.work() as work:
            user = self.authorize_credentials(work.credentials, user_id, stamp, session_id)
            return {key: user[key] for key in ("id", "username", "role")}

    def password(self, user_id, stamp, session_id, current_password, new_password):
        # Authority precedes validation; no caller can select another account.
        with self.work() as work:
            user = self.authorize_credentials(work.credentials, user_id, stamp, session_id)
        if (
            not isinstance(current_password, str)
            or not 1 <= len(current_password) <= 1024
        ):
            raise AccountError(
                "invalid", "Current password must contain 1–1024 characters"
            )
        AccountsService.validate_password(new_password)
        try:
            current_password.encode("utf-8")
            new_password.encode("utf-8")
        except UnicodeError as error:
            raise AccountError(
                "invalid", "Passwords must contain valid Unicode"
            ) from error
        # Expensive operations do not hold a database connection/write lock.
        valid = self.verify_password(user["password_hash"], current_password)
        if not valid:
            with self.work() as work:
                self.authorize_credentials(work.credentials, user_id, stamp, session_id)
            raise AccountError("forbidden", "Current password is incorrect")
        new_hash = self.hash_password(new_password)
        with self.work(write=True) as work:
            current = self.authorize_credentials(work.credentials, user_id, stamp, session_id)
            if not hmac.compare_digest(current["password_hash"], user["password_hash"]):
                raise AccountError(
                    "unauthenticated", "Credentials changed; sign in again"
                )
            if not work.credentials.replace(user_id, user["password_hash"], new_hash):
                raise AccountError(
                    "unauthenticated", "Credentials changed; sign in again"
                )
            work.commit()
        # The old hash stamp is now invalid for every cookie and device token.
        # Do not issue/clear a cookie: a delayed response must not replace a newer login.
        return dict(success=True, requires_login=True)
