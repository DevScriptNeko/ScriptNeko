"""One transaction replaces an admin password and revokes old authorities."""
from .sqlite import UnitOfWork


class RecoveryRepository:
    def __init__(self, connection):
        self.connection = connection

    def named(self, username):
        row = self.connection.execute(
            'SELECT id,role,is_active FROM translator_users WHERE username=?', (username,)).fetchone()
        return dict(row) if row else None

    def replace(self, user_id, password_hash, reactivate):
        self.connection.execute(
            'UPDATE translator_users SET password_hash=?, is_active=CASE WHEN ? THEN 1 ELSE is_active END WHERE id=? AND role=?',
            (password_hash, int(reactivate), user_id, 'admin'))
        # The DB trigger also revokes browser sessions. Explicit revocation
        # documents the recovery contract and covers old credential projections.
        self.connection.execute('UPDATE browser_sessions SET revoked=1 WHERE user_id=?', (user_id,))
        self.connection.execute('UPDATE mcp_oauth_grants SET revoked=1 WHERE user_id=?', (user_id,))
        self.connection.execute('UPDATE mcp_oauth_requests SET consumed=1 WHERE user_id=?', (user_id,))


class RecoveryWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.recovery = RecoveryRepository(self.connection)
        return self
