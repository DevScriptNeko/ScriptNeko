"""Private durable browser-session registry. Raw cookie tokens are never stored."""

import sqlite3
from scriptneko.services.accounts import AccountError
from .sqlite import UnitOfWork


class SessionsRepository:
    def __init__(self, connection):
        self.connection = connection

    def user(self, uid):
        row = self.connection.execute(
            "SELECT id,username,role,is_active,password_hash FROM translator_users WHERE id=?",
            (uid,),
        ).fetchone()
        return dict(row) if row else None

    def named(self, username):
        row = self.connection.execute(
            "SELECT id,username,role,is_active,password_hash FROM translator_users WHERE username=?",
            (username,),
        ).fetchone()
        return dict(row) if row else None

    def get(self, key):
        row = self.connection.execute(
            "SELECT user_id,stamp,expires_at,revoked FROM browser_sessions WHERE token_hash=?",
            (key,),
        ).fetchone()
        return dict(row) if row else None

    def create(self, key, uid, stamp, nonce, expires):
        try:
            self.connection.execute(
                "INSERT INTO browser_sessions(token_hash,user_id,stamp,login_key,expires_at) VALUES (?,?,?,?,?)",
                (key, uid, stamp, nonce, expires),
            )
        except sqlite3.IntegrityError as error:
            if self.connection.execute(
                "SELECT 1 FROM browser_sessions WHERE login_key=?", (nonce,)
            ).fetchone():
                raise AccountError(
                    "conflict", "Login form already used; reload and check your session"
                ) from error
            raise

    def revoke(self, key):
        self.connection.execute(
            "UPDATE browser_sessions SET revoked=1 WHERE token_hash=?", (key,)
        )

    def prune(self, now):
        self.connection.execute(
            "DELETE FROM browser_sessions WHERE expires_at<=?", (now,)
        )


class SessionsWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.sessions = SessionsRepository(self.connection)
        return self
