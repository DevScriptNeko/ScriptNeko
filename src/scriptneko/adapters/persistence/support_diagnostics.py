"""Support receipts are installation data, never portable project sections."""
import json
from .self_account import CredentialsUnitOfWork


class SupportDiagnosticRepository:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def decode(row):
        if row is None:
            return None
        result = dict(row)
        result['report'] = json.loads(result['report']) if result['report'] else None
        return result

    def by_operation(self, actor, operation):
        return self.decode(self.connection.execute('SELECT * FROM support_diagnostic_reports WHERE actor_id=? AND operation_id=?',
            (actor, operation)).fetchone())

    def by_id(self, actor, identity):
        return self.decode(self.connection.execute('SELECT * FROM support_diagnostic_reports WHERE actor_id=? AND id=?',
            (actor, identity)).fetchone())

    def purge(self, now):
        self.connection.execute("UPDATE support_diagnostic_reports SET report=NULL WHERE expires_at<=? AND state!='running'", (now,))
        self.connection.execute("DELETE FROM support_diagnostic_reports WHERE costly=0 AND expires_at<=? AND state!='running'", (now,))

    def live_count(self, now):
        return self.connection.execute("SELECT count(*) FROM support_diagnostic_reports WHERE expires_at>? OR state='running'", (now,)).fetchone()[0]

    def recent_count(self, now):
        return self.connection.execute('SELECT count(*) FROM support_diagnostic_reports WHERE created_at>?', (now - 86400,)).fetchone()[0]

    def reserve(self, record):
        self.connection.execute('''INSERT INTO support_diagnostic_reports
            (id,actor_id,operation_id,fingerprint,costly,state,created_at,expires_at)
            VALUES (:id,:actor_id,:operation_id,:fingerprint,:costly,:state,:created_at,:expires_at)''', record)

    def finish(self, identity, state, report, expires_at):
        encoded = json.dumps(report, ensure_ascii=False, allow_nan=False)
        self.connection.execute("UPDATE support_diagnostic_reports SET state=?,report=?,expires_at=? WHERE id=? AND state='running'",
            (state, encoded, expires_at, identity))

    def recover(self, now):
        report = json.dumps({'report_version': 1, 'checks': {'collection': {'status': 'failed',
            'code': 'check_interrupted', 'outcome': 'uncertain', 'retry_automatic': False}}})
        self.connection.execute("UPDATE support_diagnostic_reports SET state='interrupted',report=?,expires_at=? WHERE state='running'",
            (report, now + 3600))


class SupportDiagnosticWork(CredentialsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.diagnostics = SupportDiagnosticRepository(self.connection)
        return self
