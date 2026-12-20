"""V52: private account-owned assistant turns, exchanges and command receipts."""
import json


def assistant_navigation(conn, _):
    """V66: retain one inert model target; old answers never gain navigation."""
    conn.execute('ALTER TABLE ai_assistant_turns ADD COLUMN navigation TEXT')


def ai_assistant(conn, _):
    conn.execute('''CREATE TABLE ai_assistant_turns (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        actor_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
        message TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('queued','running','uncertain','failed','completed','cancelled')),
        provider_plan TEXT NOT NULL, context TEXT NOT NULL, history TEXT NOT NULL,
        facts TEXT NOT NULL, answer TEXT, proposals TEXT NOT NULL, tag_suggestions TEXT NOT NULL,
        calls_used INTEGER NOT NULL DEFAULT 0 CHECK(calls_used BETWEEN 0 AND 2),
        tokens_used INTEGER NOT NULL DEFAULT 0 CHECK(tokens_used>=0), usage_known INTEGER NOT NULL DEFAULT 1,
        error_code TEXT, lease_owner TEXT, lease_until REAL,
        review_result TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
        UNIQUE(actor_id,operation_id))''')
    conn.execute("CREATE UNIQUE INDEX ai_assistant_active_actor ON ai_assistant_turns(actor_id) WHERE state IN ('queued','running','uncertain')")
    conn.execute('CREATE INDEX ai_assistant_private_page ON ai_assistant_turns(actor_id,project_id,created_at,id)')
    conn.execute('''CREATE TABLE ai_assistant_exchanges (
        id TEXT PRIMARY KEY, turn_id TEXT NOT NULL REFERENCES ai_assistant_turns(id) ON DELETE CASCADE,
        number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 2),
        state TEXT NOT NULL CHECK(state IN ('dispatching','received','completed','uncertain','failed')),
        request TEXT, response TEXT, usage_tokens INTEGER, created_at REAL NOT NULL,
        UNIQUE(turn_id,number))''')
    conn.execute('''CREATE TABLE ai_assistant_operations (
        actor_id INTEGER NOT NULL REFERENCES translator_users(id) ON DELETE CASCADE,
        operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(actor_id,operation_id))''')


def assistant_graphics_actions(conn, _):
    """V56: one graphics action protocol; never invent missing historical evidence."""
    conn.execute('ALTER TABLE ai_assistant_turns RENAME COLUMN graphics_proposals TO graphics_actions')
    for row in conn.execute('SELECT id,graphics_actions,review_result,state,context,facts FROM ai_assistant_turns').fetchall():
        proposals=json.loads(row['graphics_actions'])
        actions=[]
        for proposal in proposals:
            actions.append(dict(name='update_graphic_text',arguments={key:proposal[key] for key in
                ('graphic_id','locale','expected_revision','expected_graphic_revision','expected_source_version_id','target_text')},
                rationale=proposal.get('rationale','')))
        review=json.loads(row['review_result']) if row['review_result'] else {}
        prior=review.pop('graphics_changes',{})
        if actions:
            applied=prior.get('proposal_indexes',[])
            # Old facts had no complete shared comment/tag/task snapshot. Keep
            # their suggestion text readable; do not rebase them to today's data.
            review['graphics_actions']=dict(action_indexes=applied,
                results=[dict(action_index=index,result=value) for index,value in zip(applied,prior.get('graphics',[]))],
                retired_indexes=[index for index in range(len(actions)) if index not in applied],
                retired_reason='evidence_unavailable')
        context=json.loads(row['context']);facts=json.loads(row['facts'])
        active=row['state'] in ('queued','running') and (actions or context.get('_graphic_image') or
            any(key in facts for key in ('selected_graphic','list_graphics','graphic_details')))
        conn.execute('UPDATE ai_assistant_turns SET graphics_actions=?,review_result=? WHERE id=?',
            (json.dumps(actions,ensure_ascii=False),json.dumps(review,ensure_ascii=False) if review else None,row['id']))
        if active:
            # Preserve exact historical exchanges and retained token reservations.
            # A new model contract must never automatically replay a paid call.
            conn.execute("UPDATE ai_assistant_turns SET state='cancelled',error_code='protocol_changed',lease_owner=NULL,lease_until=NULL WHERE id=?",(row['id'],))
