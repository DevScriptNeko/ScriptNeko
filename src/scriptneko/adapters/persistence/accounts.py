"""Allowlisted account reads and transactional writes on the shared database."""

import sqlite3
from scriptneko.services.accounts import AccountError
from .sqlite import UnitOfWork

FIELDS = "id,username,role,is_active,created_at"


class AccountsRepository:
    def __init__(self, connection):
        self.conn = connection

    def has_admin(self):
        # Inactive administrators still own the installation; never reset them.
        return self.conn.execute(
            "SELECT 1 FROM translator_users WHERE role='admin' LIMIT 1"
        ).fetchone() is not None

    def enrich(self, rows):
        users = [dict(row) for row in rows]
        if not users:
            return users
        by_id = {user["id"]: user for user in users}
        for user in users:
            user.update(
                is_active=bool(user["is_active"]), projects=[], project_roles={}
            )
        marks = ",".join("?" for _ in users)
        for row in self.conn.execute(
            f"SELECT a.user_id,a.project_id FROM translator_project_access a JOIN projects p ON p.id=a.project_id WHERE p.metadata IS NOT NULL AND a.user_id IN ({marks}) ORDER BY a.project_id",
            tuple(by_id),
        ):
            by_id[row["user_id"]]["projects"].append(row["project_id"])
        for row in self.conn.execute(
            f"SELECT r.user_id,r.project_id,r.role FROM translator_user_project_roles r JOIN projects p ON p.id=r.project_id WHERE p.metadata IS NOT NULL AND r.user_id IN ({marks}) ORDER BY r.project_id,r.role",
            tuple(by_id),
        ):
            by_id[row["user_id"]]["project_roles"].setdefault(
                row["project_id"], []
            ).append(row["role"])
        return users

    def get(self, user_id):
        rows = self.enrich(
            self.conn.execute(
                f"SELECT {FIELDS} FROM translator_users WHERE id=?", (user_id,)
            )
        )
        return rows[0] if rows else None

    def list(self, limit, offset):
        total = self.conn.execute("SELECT COUNT(*) FROM translator_users").fetchone()[0]
        return self.enrich(
            self.conn.execute(
                f"SELECT {FIELDS} FROM translator_users ORDER BY id LIMIT ? OFFSET ?",
                (limit, offset),
            )
        ), total

    def create(self, username, password_hash, role, created_by):
        try:
            return self.conn.execute(
                "INSERT INTO translator_users(username,password_hash,role,created_by) VALUES (?,?,?,?)",
                (username, password_hash, role, created_by),
            ).lastrowid
        except sqlite3.IntegrityError as exc:
            if self.conn.execute(
                "SELECT 1 FROM translator_users WHERE username=?", (username,)
            ).fetchone():
                raise AccountError("conflict", "Username already exists") from exc
            raise

    def password(self, user_id, password_hash):
        self.conn.execute(
            "UPDATE translator_users SET password_hash=? WHERE id=?",
            (password_hash, user_id),
        )

    def activate(self, user_id, active):
        self.conn.execute(
            "UPDATE translator_users SET is_active=? WHERE id=?", (int(active), user_id)
        )


class AccountsUnitOfWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.accounts = AccountsRepository(self.connection)
        return self
