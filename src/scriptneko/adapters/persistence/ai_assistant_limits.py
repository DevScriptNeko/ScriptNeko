"""Atomic budget accounting on the same connection as assistant dispatch."""
from scriptneko.domain.ai_assistant_limits import periods
from scriptneko.services.edits import EditError


class AiAssistantLimitsRepository:
    def __init__(self, connection):
        self.conn = connection

    def unreconciled(self):
        return self.conn.execute('SELECT COUNT(*) FROM ai_assistant_legacy_budget_uncertainties WHERE reconciled_tokens IS NULL').fetchone()[0]

    def totals(self, now, *, uid=None, pid=None):
        day, month = periods(now)
        where, args = 'month=?', [month]
        if uid is not None:
            where += ' AND actor_id=?'
            args.append(uid)
        if pid is not None:
            where += ' AND project_id=?'
            args.append(pid)
        row = self.conn.execute('''SELECT COALESCE(SUM(CASE WHEN day=? THEN charged_tokens ELSE 0 END),0) AS daily_tokens,
            COALESCE(SUM(CASE WHEN day=? AND NOT(state='settled' AND reported_tokens=0 AND charged_tokens=0) THEN 1 ELSE 0 END),0) AS daily_calls,
            COALESCE(SUM(charged_tokens),0) AS monthly_tokens,
            COALESCE(SUM(CASE WHEN state!='settled' THEN charged_tokens ELSE 0 END),0) AS retained_tokens
            FROM ai_assistant_token_reservations WHERE ''' + where, (day, day, *args)).fetchone()
        return dict(row)

    def reservation(self, exchange_id):
        row = self.conn.execute('SELECT * FROM ai_assistant_token_reservations WHERE exchange_id=?', (exchange_id,)).fetchone()
        return dict(row) if row else None

    def reserve(self, exchange_id, uid, pid, amount, output_limit, now, installation, account, membership=None, *, detailed_errors=False):
        if self.unreconciled():
            raise EditError('budget_unreconciled','An old unbounded provider outcome needs operator reconciliation before any new paid chat call')
        prior = self.reservation(exchange_id)
        if prior:
            # on_request can only be repeated locally for the same exact payload.
            if (prior['actor_id'],prior['project_id'],prior['reserved_tokens'],prior['output_limit']) != (uid,pid,amount,output_limit):
                raise EditError('operation_conflict', 'Assistant budget reservation changed')
            return prior
        for scope, maximum in (({},installation),({'uid':uid},account),({'uid':uid,'pid':pid},membership)):
            if maximum is None:
                continue
            used = self.totals(now, **scope)
            for key in ('daily_calls','daily_tokens','monthly_tokens'):
                if used[key] + (1 if key=='daily_calls' else amount) > maximum[key]:
                    code = ('budget_calls' if key=='daily_calls' else
                            'budget_request' if amount>maximum[key] else 'budget_tokens') if detailed_errors else 'budget'
                    raise EditError(code, 'Assistant '+key.replace('_',' ')+' allowance would be exceeded')
        day, month = periods(now)
        self.conn.execute('INSERT INTO ai_assistant_token_reservations VALUES (?,?,?,?,?,?,NULL,?,?,?,?)',
            (exchange_id,uid,pid,amount,amount,output_limit,'reserved',day,month,now))
        return self.reservation(exchange_id)

    def settle(self, exchange_id, tokens):
        if type(tokens) is not int or tokens < 0:
            raise EditError('response_invalid', 'Invalid assistant token usage')
        saved = self.reservation(exchange_id)
        if saved is None:
            raise EditError('state','Assistant response has no reserved token budget')
        if saved['state'] == 'settled':
            if saved['reported_tokens'] == tokens and tokens > 0:
                return
            raise EditError('operation_conflict','Settled assistant token usage cannot be rewritten')
        if saved['state'] == 'unknown':
            if tokens == 0:
                return
            raise EditError('operation_conflict','Unknown paid usage requires explicit operator reconciliation')
        # Zero/missing usage retains the worst-case reservation. A larger
        # reported count is charged in full and blocks future calls as needed.
        if tokens:
            self.conn.execute("UPDATE ai_assistant_token_reservations SET state='settled',reported_tokens=?,charged_tokens=? WHERE exchange_id=?", (tokens,tokens,exchange_id))
        else:
            self.conn.execute("UPDATE ai_assistant_token_reservations SET state='unknown' WHERE exchange_id=?", (exchange_id,))

    def unknown(self, exchange_id):
        self.conn.execute("UPDATE ai_assistant_token_reservations SET state='unknown' WHERE exchange_id=? AND state='reserved'", (exchange_id,))
