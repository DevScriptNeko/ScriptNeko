"""Native dialogue state and scheduling, independent of Tk and Windows.

The view supplies text(), replace_text(), present(), apply_spelling_settings(), status(), conflict(),
changed(), destroy() and the scheduler after()/after_cancel(). Worker callbacks
are queued; only the UI's periodic drain accesses widgets or mutates drafts.
"""
from queue import Empty, SimpleQueue
import threading
from scriptneko.localization import Localizations


class OverlayController:
    def __init__(self, view, transport, drafts, scheduler, *, translate=None):
        self.tr = translate or Localizations().text
        self.view, self.transport, self.drafts, self.scheduler = view, transport, drafts, scheduler
        self.entry = None
        self.index, self.total, self.live = -1, 0, None
        self.dirty = False
        self.closed = False
        self.pending = set()
        self.connected = self.loaded = self.polling = self.refresh = False
        self.read_failures = 0
        self.status_is_read_error = False
        self.poll_timer = self.save_timer = self.reconnect_timer = self.drain_timer = None
        self.queue = SimpleQueue()

    def start(self):
        self._drain()
        self.schedule_poll(0)
        self.reconnect_timer = self.scheduler.after(0, self.listen)

    def dispatch(self, callback):
        if not self.closed:
            self.queue.put(callback)

    def _status(self, text, *, read_error=False):
        self.status_is_read_error = read_error
        self.view.status(text)

    def _drain(self):
        if self.closed:
            return
        for _ in range(100):
            try:
                callback = self.queue.get_nowait()
            except Empty:
                break
            callback()
            if self.closed:
                return
        self.drain_timer = self.scheduler.after(25, self._drain)

    def cancel(self, name):
        timer = getattr(self, name)
        if timer is not None:
            self.scheduler.after_cancel(timer)
            setattr(self, name, None)

    def listen(self):
        self.reconnect_timer = None
        if not self.closed:
            self.transport.listen(lambda: self.dispatch(self.opened),
                                  lambda: self.dispatch(lambda: self.schedule_poll(0, refresh=True)),
                                  lambda: self.dispatch(self.disconnected))

    def opened(self):
        self.connected = True
        if self.loaded and not self.polling:
            self.cancel('poll_timer')

    def disconnected(self):
        self.connected = False
        self.schedule_poll(800)
        if self.reconnect_timer is None:
            self.reconnect_timer = self.scheduler.after(1500, self.listen)

    def schedule_poll(self, delay=2000, *, refresh=False):
        if self.closed:
            return
        self.cancel('poll_timer')
        if self.polling:
            self.refresh |= refresh
        else:
            self.poll_timer = self.scheduler.after(delay, self.poll)

    def poll(self):
        self.poll_timer = None
        if self.closed or self.polling:
            return
        self.polling = True
        index = self.index
        def worker():
            try:
                result = self.transport.request('/state' + ('' if index < 0 else '?index=' + str(index)))
            except OSError:
                result = {'success': False, 'code': 'transport_unavailable'}
            except ValueError:
                result = {'success': False, 'code': 'transport_invalid_response'}
            self.dispatch(lambda: self.apply_state(result))
        threading.Thread(target=worker, daemon=True).start()

    def apply_state(self, result):
        self.polling = False
        if self.closed:
            return
        if self.refresh:
            self.refresh = False
            self.schedule_poll(10)
            return
        if not result.get('success'):
            key={'transport_unavailable':'native.serverUnreachable','transport_invalid_response':'native.readFailed'}.get(result.get('code'))
            if result.get('code') == 'transport_unavailable':
                self.read_failures += 1
            else:
                self.read_failures = 0
            if result.get('code') != 'transport_unavailable' or self.read_failures >= 2:
                self._status(self.tr(key) if key else result.get('error') or self.tr('native.readFailed'), read_error=True)
            self.schedule_poll(700)
            return
        self.read_failures = 0
        if self.status_is_read_error:
            self._status('')
        self.loaded = True
        self.view.apply_spelling_settings(result.get('spelling'))
        live, index = int(result.get('live_index', -1)), int(result.get('index', -1))
        if live >= 0 and live != self.live:
            self.live = live
            if live != self.index and index != live:
                self.save_now()
                self.index = live
                self.schedule_poll(10)
                return
        self.index, self.total = index, int(result.get('total', 0))
        incoming = result.get('entry')
        if incoming:
            self.show_entry(incoming)
        else:
            self.save_now()
            self.entry, self.dirty = None, False
            self.view.replace_text('', reset_undo=True)
            self.view.present({}, -1, 0)
            self._status(self.tr('native.noDialogues'))
        if not self.connected:
            self.schedule_poll()

    def show_entry(self, incoming):
        changed = not self.entry or self.entry['id'] != incoming['id']
        if changed:
            self.save_now()
            self.entry = dict(incoming)
            draft = self.drafts.get(incoming['id'])
            if draft and draft.get('unverified'):
                # Legacy folder-scoped files cannot prove server/project ownership.
                # Preserve their text but force an explicit comparison before save.
                draft['remote'] = dict(incoming)
                self.drafts.persist()
            self.view.replace_text(draft['content'] if draft else incoming.get('target_text', ''), reset_undo=True)
            self.dirty = bool(draft)
            self._status(self.tr('native.unsavedDraft') if draft else '')
        elif not self.dirty:
            if incoming.get('revision', -1) < self.entry.get('revision', -1):
                return
            if self.view.text() != (incoming.get('target_text') or ''):
                self.view.replace_text(incoming.get('target_text') or '', reset_undo=True)
            self.entry = dict(incoming)
        if self.dirty and incoming.get('revision', -1) >= self.entry.get('revision', -1):
            self.entry = dict(incoming)
            draft = self.drafts.get(incoming['id'])
            if draft and incoming.get('revision', -1) > draft['revision']:
                draft['remote'] = dict(incoming)
                self.drafts.persist()
        self.view.present(self.entry, self.index, self.total)

    def text_modified(self):
        if self.closed or not self.entry:
            return
        self.dirty = True
        draft = self.drafts.edit(self.entry, self.view.text())
        self.view.changed()
        self.cancel('save_timer')
        if draft.get('remote'):
            self._status(self.tr('native.compareConflict'))
        else:
            self._status(self.tr('native.editing'))
            self.save_timer = self.scheduler.after(650, self.save_now)

    def save_now(self):
        self.cancel('save_timer')
        if self.closed or not self.dirty or not self.entry:
            return
        identity = self.entry['id']
        content = self.view.text()
        draft = self.drafts.edit(self.entry, content)
        if identity in self.pending:
            return
        if draft.get('remote') and (draft.get('unverified') or not draft.get('request')):
            self.resolve_conflict(identity)
            return
        try:
            request = self.drafts.begin(self.entry, content)
        except ValueError:
            self._status(self.tr('native.invalidDraftIdentity'))
            return
        self.pending.add(identity)
        self._status(self.tr('native.saving'))
        def worker():
            try:
                result = self.transport.save(request)
            except (OSError, ValueError):
                result = {'success': False, 'uncertain': True, 'error': self.tr('native.connectionLost')}
            self.dispatch(lambda: self.save_finished(identity, request['content'], result))
        threading.Thread(target=worker, daemon=True).start()

    def save_finished(self, identity, content, result):
        if self.closed:
            return
        self.pending.discard(identity)
        self.drafts.finish(identity, content, result)
        if not self.entry or self.entry['id'] != identity:
            return
        if result.get('success'):
            saved = result['entries'][0]
            if saved['revision'] >= self.entry.get('revision', -1):
                self.entry.update(saved)
            remaining = self.drafts.get(identity)
            self.dirty = bool(remaining)
            self._status(self.tr('native.unsavedChanges') if remaining else self.tr('native.saved'))
            if remaining and not remaining.get('remote'):
                self.save_timer = self.scheduler.after(0, self.save_now)
        elif result.get('code') == 'conflict' and not result.get('uncertain'):
            self._status(self.tr('native.conflictRetained'))
            self.resolve_conflict(identity)
        else:
            self._status(self.tr('native.saveFailed'))

    def resolve_conflict(self, identity):
        draft = self.drafts.get(identity)
        if not draft or not draft.get('remote'):
            return
        answer = self.view.conflict(draft)
        # A modal can run a nested event loop; never apply to another entry.
        if answer is None or self.closed or not self.entry or self.entry['id'] != identity:
            return
        remote = self.drafts.resolve(identity, answer)
        self.entry.update(remote)
        if answer:
            self.save_now()
        else:
            self.dirty = False
            self.show_entry(remote)

    def navigate(self, delta):
        if not self.total or self.closed:
            return
        index = max(0, min(self.total - 1, self.index + delta))
        if index != self.index:
            self.save_now()
            self.index = index
            self.schedule_poll(10, refresh=True)

    def close(self):
        if self.closed:
            return
        if self.dirty and self.entry:
            self.drafts.edit(self.entry, self.view.text())
        self.drafts.persist()
        self.closed = True
        for name in ('poll_timer', 'save_timer', 'reconnect_timer', 'drain_timer'):
            self.cancel(name)
        self.transport.close()
        self.view.destroy()
