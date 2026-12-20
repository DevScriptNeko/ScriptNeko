"""Account administration policy; transport and password hashing are injected."""

from typing import Callable, Protocol
from .password_policy import validate_new_password


class AccountError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class AccountsRepository(Protocol):
    def has_admin(self) -> bool: ...
    def get(self, user_id: int) -> dict | None: ...
    def list(self, limit: int, offset: int) -> tuple[list[dict], int]: ...
    def create(
        self, username: str, password_hash: str, role: str, created_by: int | None
    ) -> int: ...
    def password(self, user_id: int, password_hash: str) -> None: ...
    def activate(self, user_id: int, active: bool) -> None: ...


class AccountsWork(Protocol):
    accounts: AccountsRepository

    def __enter__(self) -> "AccountsWork": ...
    def __exit__(self, *args): ...
    def commit(self) -> None: ...


class AccountsService:
    def __init__(
        self, work: Callable[..., AccountsWork], hash_password: Callable[[str], str]
    ):
        self.work = work
        self.hash_password = hash_password

    @staticmethod
    def admin(repo, actor_id):
        actor = repo.get(actor_id) if type(actor_id) is int else None
        if not actor or not actor["is_active"]:
            raise AccountError("unauthenticated", "Active account required")
        if actor["role"] != "admin":
            raise AccountError("forbidden", "Administrator required")

    @staticmethod
    def target(repo, user_id):
        if type(user_id) is not int or not 0 < user_id < 1 << 63:
            raise AccountError("invalid", "Positive 64-bit integer user_id required")
        user = repo.get(user_id)
        if not user:
            raise AccountError("not_found", "User not found")
        return user

    @staticmethod
    def validate_password(password):
        try:
            validate_new_password(password)
        except ValueError as error:
            raise AccountError("invalid", str(error)) from error

    def list(self, actor_id, limit=100, offset=0):
        with self.work() as work:
            self.admin(work.accounts, actor_id)
            if (
                type(limit) is not int
                or not 1 <= limit <= 100
                or type(offset) is not int
                or not 0 <= offset <= 2147483647
            ):
                raise AccountError("invalid", "Invalid pagination")
            users, total = work.accounts.list(limit, offset)
            return {"items": users, "total": total, "limit": limit, "offset": offset}

    def get(self, actor_id, user_id):
        with self.work() as work:
            self.admin(work.accounts, actor_id)
            return self.target(work.accounts, user_id)

    def create(self, actor_id, username, password, role="translator"):
        with self.work() as work:
            self.admin(work.accounts, actor_id)
            if not isinstance(username, str) or not 3 <= len(username.strip()) <= 100:
                raise AccountError("invalid", "Username must contain 3–100 characters")
            try:
                username.encode("utf-8")
            except UnicodeError as error:
                raise AccountError("invalid", "Username must contain valid Unicode") from error
            if not isinstance(role, str) or role not in {"admin", "translator"}:
                raise AccountError("invalid", "Invalid account role")
            self.validate_password(password)
        # Hashing must not hold a connection or serialize unrelated edits.
        # Authority is checked again when publishing against the current DB.
        password_hash = self.hash_password(password)
        with self.work(write=True) as work:
            self.admin(work.accounts, actor_id)
            uid = work.accounts.create(
                username.strip(), password_hash, role, actor_id
            )
            result = work.accounts.get(uid)
            work.commit()
            return result

    def password(self, actor_id, user_id, password):
        with self.work() as work:
            self.admin(work.accounts, actor_id)
            self.target(work.accounts, user_id)
            self.validate_password(password)
        password_hash = self.hash_password(password)
        with self.work(write=True) as work:
            self.admin(work.accounts, actor_id)
            self.target(work.accounts, user_id)
            work.accounts.password(user_id, password_hash)
            work.commit()

    def activate(self, actor_id, user_id, active):
        with self.work(write=True) as work:
            self.admin(work.accounts, actor_id)
            self.target(work.accounts, user_id)
            if type(active) is not bool:
                raise AccountError("invalid", "active must be a boolean")
            if user_id == actor_id and not active:
                raise AccountError("conflict", "Cannot deactivate yourself")
            work.accounts.activate(user_id, active)
            result = work.accounts.get(user_id)
            work.commit()
            return result
