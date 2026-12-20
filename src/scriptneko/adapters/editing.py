"""Explicit document adoption and outbox delivery supplied by bootstrap."""
import json
import threading
import time
from uuid import uuid4
from scriptneko.services.edits import Edit, EditError
from .persistence.edits import ENTRY_SELECT

# Bound both write transactions and the at-least-once replay window after a crash.
DELIVERY_RECEIPT_BATCH = 25


class Editing:
    def __init__(self, work, service, observe):
        self.work, self.service, self.observe = work, service, observe
        self.delivery_lock = threading.Lock()
        self.receivers = lambda: {'editor': self.observe}
        # Internal adapters may opt into bounded delivery with explicit event
        # acknowledgements. Plugin/realtime callbacks remain per event.
        self.batch_receivers = lambda: {}

    def import_units(self, actor, project_id, document_id, units):
        """Adopt unseen source units; never refill a previously imported blank.

        Divergent existing DB/file values are reported, not silently imported.
        Initial adoption for AI/review. Reviewed external file changes
        use DocumentTransfers; this path cannot overwrite existing source/text.
        """
        with self.work(write=True) as work:
            conflicts = self.import_units_in_work(work, actor, project_id, document_id, units)
            work.commit()
        self.service.publish()
        return conflicts

    def import_units_in_work(self, work, actor, project_id, document_id, units):
        """Adopt within the caller's transaction; caller commits and publishes."""
        if not isinstance(units, list) or any(not isinstance(u, dict) or not isinstance(u.get('source_text'), str) for u in units):
            raise EditError('invalid', 'Source units must contain text')
        keys = [u.get('unit_id') for u in units]
        if any(not isinstance(k, str) or not k for k in keys) or len(keys) != len(set(keys)):
            raise EditError('invalid', 'Missing or duplicate external dialogue keys')
        conflicts, new_ids = [], []
        policy = work.edits.authorize(actor, project_id, 'import')
        if not policy['admin'] and policy['max_status'] < 1:
            raise EditError('role_forbidden', 'A dialogue editing role is required for adoption')
        if not work.connection.execute('''SELECT 1 FROM documents WHERE id=? AND project_id=?''',
                                       (document_id, project_id)).fetchone():
            raise EditError('not_found', 'Document not found in project')
        for unit in units:
            old = work.connection.execute('SELECT * FROM translator_editor_entries WHERE document_id=? AND unit_id=?',
                (document_id, unit['unit_id'])).fetchone()
            if old:
                source_differs = old['source_text'] != unit['source_text']
                target_differs = 'target_text' in unit and (old['target_text'] or '') != (unit['target_text'] or '')
                if source_differs or target_differs:
                    conflicts.append({'id': old['id'], 'unit_id': old['unit_id'], 'revision': old['revision'],
                        'source_changed': source_differs, 'database_text': old['target_text'], 'file_text': unit.get('target_text')})
                continue
            cursor = work.connection.execute('''INSERT INTO translator_editor_entries
                (document_id,unit_id,source_text,speaker,unit_order) VALUES (?,?,?,?,?)''',
                (document_id, unit['unit_id'], unit['source_text'], unit.get('speaker'), unit.get('order', 0)))
            if unit.get('target_text') is not None:
                new_ids.append((cursor.lastrowid, unit['target_text']))
        if new_ids:
            records = [(work.edits.entry(identity), target) for identity, target in new_ids]
            edits = [Edit(e['project_id'], e['document_id'], e['id'], 0, {'target_text': text}) for e, text in records]
            self.service.apply_in_work(work, actor, edits, uuid4().hex, surface='import')
        return conflicts

    def entries(self, project_id, document_id=None):
        with self.work() as work:
            return self.entries_in_work(work, project_id, document_id)

    def entries_in_work(self, work, project_id, document_id=None):
        query, args = ENTRY_SELECT + ' AND p.id=?', [project_id]
        if document_id is not None:
            query += ' AND e.document_id=?'
            args.append(document_id)
        return [dict(r) for r in work.connection.execute(query + ' ORDER BY d.file_key,e.unit_order,e.id', args)]

    def pending_exports(self, project_id, document_id):
        with self.work() as work:
            return work.connection.execute('''SELECT COUNT(*) FROM edit_outbox e
                WHERE NOT EXISTS (SELECT 1 FROM event_deliveries d WHERE d.event_id=e.id AND d.receiver='export' AND d.delivered_at IS NOT NULL)
                AND project_id=?
                AND json_extract(payload,'$.document_id')=?
                AND json_extract(payload,'$.surface')!='import'
                AND json_type(payload,'$.changes.target_text') IS NOT NULL''', (project_id, document_id)).fetchone()[0]

    def deliver(self, limit=100, *, force=True):
        if not self.delivery_lock.acquire(blocking=False):
            return
        try:
            receivers = self.receivers()
            batch_receivers = self.batch_receivers()
            # Register a bounded page. Each receiver has its own cursor/backoff;
            # a broken early event cannot starve unrelated deliveries.
            with self.work(write=True) as work:
                pending = work.connection.execute('SELECT id FROM edit_outbox WHERE delivered_at IS NULL AND NOT EXISTS (SELECT 1 FROM event_deliveries WHERE event_id=edit_outbox.id) ORDER BY rowid LIMIT ?', (limit,)).fetchall()
                for row in pending:
                    for receiver in receivers:
                        work.connection.execute('INSERT OR IGNORE INTO event_deliveries(event_id,receiver) VALUES (?,?)', (row['id'], receiver))
                work.commit()
            for name, receive in receivers.items():
                with self.work() as work:
                    pending = [dict(r) for r in work.connection.execute('''SELECT e.id,e.payload,d.attempts FROM event_deliveries d JOIN edit_outbox e ON e.id=d.event_id
                        WHERE d.receiver=? AND d.delivered_at IS NULL AND (? OR d.next_run<=?) ORDER BY d.next_run,e.rowid LIMIT ?''', (name, force, time.time(), limit))]
                for start in range(0, len(pending), DELIVERY_RECEIPT_BATCH):
                    completed = []
                    # Receiver code runs outside every database transaction. It may
                    # use its own writer or invoke another service in this runtime.
                    rows = pending[start:start + DELIVERY_RECEIPT_BATCH]
                    if name in batch_receivers:
                        acknowledged = set()
                        try:
                            result = batch_receivers[name]([json.loads(row['payload']) for row in rows])
                            if not isinstance(result, (set, frozenset)) or not result <= {row['id'] for row in rows}:
                                raise ValueError('Invalid batch delivery acknowledgement')
                            acknowledged = result
                        except Exception:
                            pass  # No acknowledgement means retry, never silent success.
                        completed = [(row, row['id'] not in acknowledged) for row in rows]
                    else:
                        for row in rows:
                            failed = False
                            try:
                                receive(json.loads(row['payload']))
                            except Exception:
                                failed = True
                            completed.append((row, failed))
                    with self.work(write=True) as work:
                        for row, failed in completed:
                            work.connection.execute('''UPDATE event_deliveries SET attempts=attempts+1,delivered_at=?,next_run=?,error_code=? WHERE event_id=? AND receiver=?''',
                                (None if failed else time.time(), time.time() + min(300, 2 ** min(row['attempts'] + 1, 8)) if failed else 0,
                                 'receiver_failed' if failed else None, row['id'], name))
                            work.connection.execute('UPDATE edit_outbox SET attempts=attempts+1 WHERE id=?', (row['id'],))
                            work.connection.execute('''UPDATE edit_outbox SET delivered_at=CURRENT_TIMESTAMP WHERE id=? AND NOT EXISTS
                                (SELECT 1 FROM event_deliveries WHERE event_id=? AND delivered_at IS NULL)''', (row['id'], row['id']))
                        work.commit()
        finally:
            self.delivery_lock.release()
