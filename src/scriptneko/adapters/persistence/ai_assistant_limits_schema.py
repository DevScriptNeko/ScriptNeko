"""V54: canonical member grants and durable paid-call budget reservations."""
from datetime import datetime, timezone
import json


def ai_assistant_limits(conn, _):
    conn.execute('ALTER TABLE translator_project_access ADD COLUMN allow_ai_chat INTEGER NOT NULL DEFAULT 0 CHECK(allow_ai_chat IN (0,1))')
    conn.execute('ALTER TABLE translator_project_access ADD COLUMN ai_chat_revision INTEGER NOT NULL DEFAULT 0 CHECK(ai_chat_revision>=0)')
    conn.execute('ALTER TABLE translator_project_access ADD COLUMN ai_chat_daily_tokens INTEGER NOT NULL DEFAULT 100000 CHECK(ai_chat_daily_tokens>0)')
    conn.execute('ALTER TABLE translator_project_access ADD COLUMN ai_chat_daily_calls INTEGER NOT NULL DEFAULT 20 CHECK(ai_chat_daily_calls>0)')
    conn.execute('ALTER TABLE translator_project_access ADD COLUMN ai_chat_monthly_tokens INTEGER NOT NULL DEFAULT 1000000 CHECK(ai_chat_monthly_tokens>0)')
    # This ledger deliberately survives deletion of private turns/exchanges.
    # No FK to a removable chat row or account: clearing history/account must
    # never refund a paid request or reset the installation's global usage.
    conn.execute('''CREATE TABLE ai_assistant_token_reservations (
        exchange_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL, project_id TEXT NOT NULL,
        reserved_tokens INTEGER NOT NULL CHECK(reserved_tokens>0),
        charged_tokens INTEGER NOT NULL CHECK(charged_tokens>=0),
        output_limit INTEGER CHECK(output_limit IS NULL OR output_limit BETWEEN 256 AND 8192),
        reported_tokens INTEGER, state TEXT NOT NULL CHECK(state IN ('reserved','settled','unknown')),
        day TEXT NOT NULL, month TEXT NOT NULL, created_at REAL NOT NULL)''')
    conn.execute('CREATE INDEX ai_assistant_budget_day ON ai_assistant_token_reservations(day,actor_id,project_id)')
    conn.execute('CREATE INDEX ai_assistant_budget_month ON ai_assistant_token_reservations(month,actor_id,project_id)')
    conn.execute('''CREATE TABLE ai_assistant_legacy_budget_uncertainties (
        evidence_id TEXT PRIMARY KEY, actor_id INTEGER NOT NULL, project_id TEXT,
        created_at REAL, evidence_kind TEXT NOT NULL CHECK(evidence_kind IN ('unbounded_exchange','retired_admission')),
        reconciled_tokens INTEGER, reconciled_at REAL,
        CHECK(reconciled_tokens IS NULL OR reconciled_tokens>=0))''')
    # Historic responses had no enforced output budget. Preserve actual usage,
    # and never invent a finite token reservation for an unknown old outcome.
    # A retained request proves admission into the provider path; without a
    # request journal, the old transport could not yet have been invoked.
    for row in conn.execute('''SELECT e.id,e.usage_tokens,e.created_at,e.request,t.actor_id,t.project_id
            FROM ai_assistant_exchanges e JOIN ai_assistant_turns t ON t.id=e.turn_id''').fetchall():
        tokens = row['usage_tokens']
        if type(tokens) is int and tokens > 0:
            stamp = datetime.fromtimestamp(row['created_at'],timezone.utc)
            conn.execute('INSERT INTO ai_assistant_token_reservations VALUES (?,?,?,?,?,NULL,?,?,?,?,?)',
                (row['id'],row['actor_id'],row['project_id'],tokens,tokens,tokens,'settled',
                 stamp.strftime('%Y-%m-%d'),stamp.strftime('%Y-%m'),row['created_at']))
        elif row['request'] is not None:
            conn.execute("INSERT INTO ai_assistant_legacy_budget_uncertainties VALUES (?,?,?,?,'unbounded_exchange',NULL,NULL)",
                (row['id'],row['actor_id'],row['project_id'],row['created_at']))
    # Pre-budget conversation erasure kept only the admission tombstone.
    # Without an extant turn there is no evidence that its call was unpaid;
    # retain the uncertainty with unknown project/time instead of guessing.
    for row in conn.execute('SELECT actor_id,operation_id,result FROM ai_assistant_operations').fetchall():
        result = json.loads(row['result'])
        if (type(result) is dict and result.get('kind')=='admission'
                and not conn.execute('SELECT 1 FROM ai_assistant_turns WHERE id=?',(result.get('turn_id'),)).fetchone()):
            evidence_id=f'admission:{row["actor_id"]}:{row["operation_id"]}'
            conn.execute("INSERT INTO ai_assistant_legacy_budget_uncertainties VALUES (?,?,NULL,NULL,'retired_admission',NULL,NULL)",
                (evidence_id,row['actor_id']))
    conn.execute("UPDATE ai_assistant_turns SET state='failed',error_code='budget_required',lease_owner=NULL,lease_until=NULL WHERE state='queued'")
    conn.execute("UPDATE ai_assistant_turns SET state='uncertain',error_code='uncertain',lease_owner=NULL,lease_until=NULL WHERE state='running'")
    conn.execute('''CREATE TABLE project_ai_chat_operations (
        actor_id INTEGER NOT NULL, operation_id TEXT NOT NULL,
        project_id TEXT NOT NULL, user_id INTEGER NOT NULL, fingerprint TEXT NOT NULL,
        result TEXT NOT NULL, PRIMARY KEY(actor_id,operation_id))''')
    conn.execute('''CREATE TABLE project_ai_chat_member_versions (
        project_id TEXT NOT NULL, user_id INTEGER NOT NULL, revision INTEGER NOT NULL,
        PRIMARY KEY(project_id,user_id))''')
    conn.execute('INSERT INTO project_ai_chat_member_versions SELECT project_id,user_id,ai_chat_revision FROM translator_project_access')
