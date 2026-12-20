"""Private credential rows. Never returned directly by an HTTP adapter."""

from .sqlite import UnitOfWork


class CredentialsRepository:
    def __init__(self, connection):
        self.connection = connection

    def get(self, user_id):
        row = self.connection.execute(
            "SELECT id,username,role,is_active,password_hash FROM translator_users WHERE id=?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None

    def active_session(self, token, uid, stamp):
        import time
        from .sessions import SessionsRepository
        from scriptneko.services.sessions import digest, valid_session
        return isinstance(token,str) and valid_session(SessionsRepository(self.connection).get(digest(token)), uid, stamp, time.time())

    def replace(self, user_id, previous_hash, password_hash):
        return (
            self.connection.execute(
                "UPDATE translator_users SET password_hash=? WHERE id=? AND password_hash=? AND is_active=1",
                (password_hash, user_id, previous_hash),
            ).rowcount
            == 1
        )


class CredentialsUnitOfWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.credentials = CredentialsRepository(self.connection)
        return self
