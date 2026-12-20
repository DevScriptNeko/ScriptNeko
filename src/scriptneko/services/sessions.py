"""Credential verification and revocable browser sessions; dependencies injected."""

import hashlib
import hmac
import secrets
import time
from typing import Callable, Protocol
from .accounts import AccountError

LIFETIME = 7 * 24 * 60 * 60


class SessionRepository(Protocol):
    def user(self, uid: int) -> dict | None: ...
    def named(self, username: str) -> dict | None: ...
    def get(self, key: str) -> dict | None: ...
    def create(
        self, key: str, uid: int, stamp: str, nonce: str, expires: float
    ) -> None: ...
    def revoke(self, key: str) -> None: ...
    def prune(self, now: float) -> None: ...


class SessionWork(Protocol):
    sessions: SessionRepository

    def __enter__(self) -> "SessionWork": ...
    def __exit__(self, *args): ...
    def commit(self) -> None: ...


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def valid_session(record, user_id, stamp, now):
    return bool(
        record
        and record["user_id"] == user_id
        and not record["revoked"]
        and record["expires_at"] > now
        and hmac.compare_digest(record["stamp"], stamp)
    )


class Sessions:
    def __init__(
        self,
        work: Callable[..., SessionWork],
        verify_password: Callable[[str, str], bool],
        stamp: Callable[[dict], str],
        challenges: Callable[[dict, str], bool],
        dummy_hash: str,
        clock: Callable[[], float] = time.time,
    ):
        self.work, self.verify_password, self.stamp = work, verify_password, stamp
        self.challenges, self.dummy_hash, self.clock = challenges, dummy_hash, clock

    def current(self, credentials):
        uid, token, stamp = (
            credentials.get(k) for k in ("user_id", "auth_session", "auth_stamp")
        )
        if (
            type(uid) is not int
            or not isinstance(token, str)
            or not isinstance(stamp, str)
            or not stamp.isascii()
        ):
            return None
        with self.work() as work:
            user = work.sessions.user(uid)
            record = work.sessions.get(digest(token))
            if (
                not user
                or not user["is_active"]
                or user["role"] not in {"admin", "translator"}
            ):
                return None
            if not valid_session(
                record, uid, stamp, self.clock()
            ) or not hmac.compare_digest(stamp, self.stamp(user)):
                return None
            return user

    def login(self, data, nonce, peer):
        if not isinstance(data, dict) or set(data) != {
            "username",
            "password",
            "challenges",
        }:
            raise AccountError("invalid", "Expected username, password and challenges")
        username, password, tokens = (
            data[k] for k in ("username", "password", "challenges")
        )
        if (
            not isinstance(username, str)
            or not 1 <= len(username.strip()) <= 100
            or not isinstance(password, str)
            or not 1 <= len(password) <= 1024
            or not isinstance(tokens, dict)
            or len(tokens) > 16
            or any(
                not isinstance(k, str)
                or len(k) > 100
                or not isinstance(v, str)
                or len(v) > 4096
                for k, v in tokens.items()
            )
        ):
            raise AccountError("invalid", "Invalid login fields")
        try:
            username.encode("utf-8")
            password.encode("utf-8")
        except UnicodeError as error:
            raise AccountError("invalid", "Invalid Unicode") from error
        if not isinstance(nonce, str) or not nonce:
            raise AccountError("forbidden", "Reload the login form")
        if not self.challenges(tokens, peer):
            raise AccountError(
                "forbidden", "Verification failed; reload the login form"
            )
        with self.work() as work:
            user = work.sessions.named(username.strip())
        valid = self.verify_password(
            user["password_hash"] if user else self.dummy_hash, password
        )
        if not user or not valid or not user["is_active"]:
            raise AccountError("unauthenticated", "Invalid username or password")
        token = secrets.token_urlsafe(32)
        now = self.clock()
        with self.work(write=True) as work:
            current = work.sessions.user(user["id"])
            if (
                not current
                or not current["is_active"]
                or current["role"] not in {"admin", "translator"}
                or not hmac.compare_digest(
                    current["password_hash"], user["password_hash"]
                )
            ):
                raise AccountError(
                    "unauthenticated", "Credentials changed; reload the login form"
                )
            work.sessions.prune(now)
            work.sessions.create(
                digest(token),
                current["id"],
                self.stamp(current),
                digest(nonce),
                now + LIFETIME,
            )
            work.commit()
        return dict(
            user_id=current["id"],
            username=current["username"],
            user_role=current["role"],
            auth_stamp=self.stamp(current),
            auth_session=token,
        )

    def logout(self, token):
        if isinstance(token, str) and token:
            with self.work(write=True) as work:
                work.sessions.revoke(digest(token))
                work.commit()
