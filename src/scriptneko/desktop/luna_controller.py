# SPDX-License-Identifier: GPL-3.0-only
"""Standalone native overlay. Persist the original before presenting it to the editor."""

from collections import deque
from datetime import datetime
import os
from pathlib import Path
from queue import Empty, SimpleQueue
from uuid import uuid4

from .luna_ocr import OcrJob
from .luna_receiver import LunaReceiver
from .luna_recording import LunaRecording
from .screen_feed import ScreenFeed


class LunaController:
    HISTORY_LIMIT = 256

    def __init__(self, view, scheduler):
        self.view = view
        self.scheduler = scheduler
        self.directory = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'ScriptNeko' / 'OCR' / 'Recordings'
        self.recording = self.receiver = self.entry = None
        self._window_token = self._layout_token = None
        self.ocr_job = None
        self.screen = None
        self.screen_active = False
        self.readers = ()
        self.index = self.latest = -1
        self.closed = self.loaded = self.dirty = self.pinned = False
        self._callbacks = SimpleQueue()
        self._pending = deque()
        # Only indices, never a second copy of dialogue or translations. The
        # file contains unique lines and cannot reconstruct playback order.
        self._history = deque(maxlen=self.HISTORY_LIMIT)
        self._cursor = None
        self._status = 'disconnected'

    def dispatch(self, callback):
        self._callbacks.put(callback)

    def start(self):
        self.loaded = True
        self._show(-1)
        self.view.luna_inline.welcome()
        self._tick()

    def _tick(self):
        for _ in range(16):
            try:
                callback = self._callbacks.get_nowait()
            except Empty:
                break
            callback()
            if self.closed:
                return
        self._screen_events()
        if self.closed:
            return
        for _ in range(8):
            if self.receiver is None:
                break
            try:
                kind, value = self.receiver.events.get_nowait()
            except Empty:
                break
            if kind == 'line':
                self._status = 'connected'
                self._pending.append(value)
                if not self._flush():
                    break
            elif value == 'stopped':
                # Only spontaneous termination reaches the active receiver's
                # queue. A deliberate Pause already detached that queue.
                invalid = self._status == 'invalid'
                if self.pause(cancel_ocr=False):
                    if self.index < 0 and not self.ocr_job and self.screen is None and not self.view.settings_visible:
                        self.view.luna_inline.welcome(retry=True)
                    self.view.status(self.view.tr('native.lunaInvalid') if invalid
                                     else self.view.tr('native.lunaCheckApi'))
            else:
                self._status = value
                self._present()
                self._feedback()
        self.scheduler.after(30, self._tick)

    def _connection(self):
        tr = self.view.tr
        if self.screen is not None and self.receiver is None:
            return tr('hook.statusConnected') if self.screen_active else tr('native.screenWaiting')
        return {'connecting': tr('hook.statusConnecting'), 'connected': tr('hook.statusConnected'),
                'disconnected': tr('hook.statusDisconnected'), 'invalid': tr('hook.statusError')}[self._status]

    def _feedback(self):
        if self.dirty:
            message = self.view.tr('native.lunaSaveError')
        elif self._pending:
            message = self.view.tr('native.lunaCaptureError')
        elif self._status == 'invalid':
            message = self.view.tr('native.lunaInvalid')
        elif self._cursor is not None and self._cursor < len(self._history) - 1:
            message = (self.view.tr('native.lunaEarlier') if self._cursor < 0 else
                       self.view.tr('native.lunaHistory', dict(position=self._cursor + 1, total=len(self._history))))
        elif self.index != self.latest:
            message = self.view.tr('native.lunaPending')
        elif self.entry and self.view.luna_inline.live and not self.view.edit_mode:
            message = (self.view.tr('native.lunaEdit') if self.entry['target_text']
                       else self.view.tr('native.lunaClick'))
        elif self.index >= 0:
            message = self.view.tr('native.saved')
        else:
            message = self._connection()
        self.view.status(message)
        self.view.luna_panel.refresh()
        self.view.luna_inline.offer()
        if self.view.luna_inline.live and self._history:
            for button, delta in ((self.view.prev_button, -1), (self.view.next_button, 1)):
                self.view._theme_configure(button, state='normal' if self.can_revisit(delta) else 'disabled')

    def _present(self):
        data = self.entry or {'source_text': (self.view.tr('native.lunaListening') if self._status == 'connected'
                                              else self._connection() if self.receiver is not None
                                              else self.view.tr('native.lunaWait')), 'is_locked': True}
        if not self.entry and self.screen is not None:
            data['source_text'] = self.view.tr('native.screenReading' if self.screen_active else 'native.screenWaiting')
        label = 'Luna' if self.screen is None else ('Luna + OCR' if self.receiver else 'OCR')
        self.view.present(dict(data, speaker=label + '  ·  ' + self._connection()), self.index,
                          len(self.recording) if self.recording is not None else 0)

    def _show(self, index):
        self.index = index
        self.entry = None if index < 0 else {'source_text': self.recording.source(index),
                                            'target_text': self.recording.translation(index)}
        self.view.replace_text(self.entry['target_text'] if self.entry else '', reset_undo=True)
        if self.entry and self.view.edit_mode and self.view.luna_inline.live:
            self.view.luna_inline.select_line()
        self.view.luna_inline.hide_tip()
        self._present()
        self._feedback()

    def _stop(self):
        receiver, self.receiver = self.receiver, None
        self._status = 'disconnected'
        if receiver is not None:
            receiver.close()
            while True:
                try:
                    kind, value = receiver.events.get_nowait()
                except Empty:
                    break
                if kind == 'line':
                    self._pending.append(value)

    def _flush(self):
        # A Tk modification event may still be queued when a frame arrives.
        if self.entry and not self.save_now():
            return False
        while self._pending:
            try:
                index = self.recording.capture(self._pending[0])
            except (OSError, ValueError):
                self._stop_screen()
                self._stop()
                self._present()
                self._feedback()
                return False
            self._pending.popleft()
            if index < 0:
                continue
            self.latest = index
            if len(self._history) == self.HISTORY_LIMIT and self._cursor is not None:
                # -1 means the selected occurrence scrolled out of memory.
                self._cursor = max(-1, self._cursor - 1)
            self._history.append(index)
            if self.index >= 0 and self.view.edit_mode and index != self.index:
                self.pinned = True
            if not self.pinned:
                self._cursor = len(self._history) - 1
            if self.pinned or index == self.index:
                self._present()
            else:
                self._show(index)
        self._feedback()
        return True

    def save_now(self):
        if self.entry is None:
            return True
        text = self.view.luna_inline.target()
        if self.entry['target_text'] == text and not self.dirty:
            return True
        try:
            self.recording.save(self.index, text)
        except (OSError, ValueError):
            self.dirty = True
            self._stop_screen()
            self._stop()
            self._present()
            self._feedback()
            return False
        self.dirty = False
        self.entry['target_text'] = self.recording.translation(self.index)
        self._feedback()
        return True

    def text_modified(self):
        if self.entry:
            self.view.luna_inline.placeholder = None
            self.pinned = True
            self.view.changed()
            self.save_now()

    def commit(self, *, focus=True):
        if not self._flush():
            return
        # _flush saved the current widget synchronously. A queued Tk
        # <<Modified>> event must not pin this line again after Enter.
        self.view.translation.edit_modified(False)
        self.pinned = False
        self._cursor = len(self._history) - 1 if self._history else None
        if focus:
            self.view.root.focus_set()
        self.view._finish_edit_mode()
        if self.latest != self.index:
            self._show(self.latest)
        else:
            self._feedback()

    def navigate(self, delta):
        if self.recording and self._flush():
            index = self.index + delta
            if 0 <= index < len(self.recording):
                self.pinned = True
                self._cursor = None
                self._show(index)

    def next_untranslated(self):
        if not self.recording or not self._flush():
            return False
        count = len(self.recording)
        if self.recording.translated_count < count:
            for step in range(1, count):
                index = (self.index + step) % count
                if not self.recording.translation(index):
                    self.pinned = True
                    self._cursor = None
                    self._show(index)
                    return True
        self.view.status(self.view.tr('native.lunaNoOtherBlank'))
        return False

    def can_revisit(self, delta):
        # Unique-line navigation detaches from the timeline. Step back to
        # the latest actual occurrence instead of guessing which one it was.
        cursor = len(self._history) if self._cursor is None else self._cursor
        return delta in (-1, 1) and 0 <= cursor + delta < len(self._history)

    def revisit(self, delta):
        if not self._flush() or not self.can_revisit(delta):
            return False
        self.pinned = True
        cursor = len(self._history) if self._cursor is None else self._cursor
        self._cursor = cursor + delta
        index = self._history[self._cursor]
        if index != self.index:
            self._show(index)
        else:
            # Repeated originals share the translation, caret and undo stack.
            self._feedback()
        return True

    def _clear_history(self):
        self._history.clear()
        self._cursor = None

    @property
    def ocr_selecting(self):
        return ((self.ocr_job is not None and self.ocr_job.reader is not None)
                or (self.screen is not None and not self.screen.revealing
                    and (not self.screen.selected.is_set() or self.screen.configuring)))

    def toggle_screen(self, reader, mode=0, *, saved=False):
        if self.screen is not None:
            self._stop_screen()
            self._present()
            return self._flush()
        if self.closed or self.ocr_job is not None or reader not in self.readers or not self._flush():
            return False
        if self.recording is None and not self.select():
            return False
        if self.entry and self.view.edit_mode:
            self.pinned = True
        self.screen = ScreenFeed(reader, mode, saved=saved)
        self.view.luna_panel.ocr.busy()
        self.view._withdraw_layers()
        try:
            self.screen.start()
        except RuntimeError:
            self._stop_screen(5)
            return False
        return True

    def configure_screen(self, action):
        if self.closed or self.ocr_job is not None or not self.screen or not self._flush():
            return False
        v = self.view
        style = (v.font_size_var.get(), v.window_opacity_var.get(), v.background_opacity_var.get(),
                 v.text_opacity_var.get(), v.font_family_var.get()) if action == 'save' else None
        if not self.screen or not self.screen.configure(action, style):
            return False
        self.view.luna_panel.ocr.busy()
        self.view._withdraw_layers()
        return True

    def _load_style(self, style):
        points, opacity, background, ink, family = style
        v = self.view
        v.font_size_var.set(min(points, 24))
        v.window_opacity_var.set(max(opacity, 40))
        v.background_opacity_var.set(background)
        v.text_opacity_var.set(ink)
        if family in v.available_font_families:
            v.font_family_var.set(family)
        v._apply_settings(save=False)

    def _bind_game(self, window, layout):
        # A newly selected window must never silently append to another game's recording.
        changed = (self._window_token is not None and window != self._window_token or
                   self._layout_token is not None and layout is not None and layout != self._layout_token)
        if changed:
            self._stop()
            if not self._flush():
                return False
            if self.recording:
                try:
                    recording = self._new_recording()
                except (OSError, ValueError):
                    return False
                self.view.luna_inline.placeholder = None
                if self.view.edit_mode:
                    self.view._finish_edit_mode()
                self._use_recording(recording)
        self._window_token = window
        if changed or layout is not None:
            self._layout_token = layout
        return True

    def _screen_events(self):
        for _ in range(8):
            feed = self.screen
            if feed is None:
                return
            try:
                kind, value = feed.events.get_nowait()
            except Empty:
                return
            if kind == 'area':
                self.view.luna_inline.start()
                if self.view.settings_visible:
                    self.view.toggle_settings()
                feed.revealing = True
                self.view.reopen(focus=False)
                if self.closed or self.screen is not feed:
                    return
                self.view.luna_inline.avoid_selection(value)
                self.view.luna_panel.ocr.ready()
                feed.acknowledge()
                feed.revealing = False
            elif kind == 'game':
                # If saving the previous game fails, _flush stops the reader
                # synchronously. Its queued frames already belong to the new window.
                feed.binding = True
                if not self._bind_game(*value):
                    self._stop_screen(5)
                    self.view.status(self.view.tr('native.lunaSaveError'))
                    return
                feed.binding = False
            elif kind == 'saved':
                self._layout_token = value
            elif kind == 'style':
                self._load_style(value)
            elif kind == 'reader':
                panel = self.view.luna_panel.ocr
                reader, mode = value
                if reader not in self.readers:
                    self._stop_screen(4)
                    return
                feed.reader = panel.selected = reader
                feed.mode = mode
                panel.style.current(mode // 2)
                panel.ignore_ruby.set(bool(mode % 2))
                panel.ready()
            elif kind == 'layout':
                feed.current, feed.areas = value
                if not feed.configuring:
                    self.view.luna_inline.avoid_selection(*value)
                    self.view.luna_panel.ocr.ready()
            elif kind == 'invalid':
                feed.invalid = True
            elif kind == 'configured':
                feed.configuring = False
                if not feed.invalid and self.view.settings_visible:
                    self.view.toggle_settings()
                self.view.reopen(focus=False)
                if self.closed or self.screen is not feed:
                    return
                self.view.luna_inline.avoid_selection(feed.current, feed.areas)
                self.view.luna_panel.ocr.ready(5 if feed.invalid else 0)
            elif kind == 'active':
                self.screen_active = value
            elif kind == 'text':
                self._pending.append(value)
                if not self._flush():
                    return
                continue
            elif kind == 'end':
                self._stop_screen(value)
            self._present()
            self._feedback()
            if kind == 'end' and value != 2:
                self.view.status(self.view.luna_panel.ocr.info.cget('text'))

    def _stop_screen(self, code=2):
        feed, self.screen = self.screen, None
        self.screen_active = False
        if feed is None:
            return
        self.view.luna_inline.hide_region()
        feed.close()
        while not feed.binding:
            try:
                kind, value = feed.events.get_nowait()
            except Empty:
                break
            if kind == 'game' and not self._bind_game(*value):
                code = 5
                break
            if kind == 'saved':
                self._layout_token = value
            if kind == 'text':
                self._pending.append(value)
        self.view.luna_panel.ocr.ready(code)
        if self.view.hidden and self.ocr_job is None and not self.closed:
            self.view.reopen()

    def start_ocr(self, reader=None, *, mode=0):
        """List installed readers, or capture one choice without interrupting the receiver."""
        if self.closed or self.ocr_job is not None or self.ocr_selecting:
            return False
        if reader is not None:
            if reader not in self.readers or not self._flush():
                return False
            if self.recording is None and not self.select():
                return False
            if self.entry and self.view.edit_mode:
                self.pinned = True
        self.ocr_job = OcrJob(reader, self.dispatch, self._finish_ocr)
        self.ocr_job.mode = mode
        self.view.luna_panel.ocr.busy()
        if reader is not None:
            self.view._withdraw_layers()
        try:
            self.ocr_job.start()
        except RuntimeError:
            self._finish_ocr(self.ocr_job, 5, None)
            return False
        return True

    def _finish_ocr(self, job, code, result):
        # A queued completion can outlive Pause, New, Save copy or Resume.
        if self.closed or job is not self.ocr_job:
            return
        self.ocr_job = None
        if job.reader is None:
            self.readers = result if not code else ()
            self.view.luna_panel.ocr.ready(code)
            return
        if code == 4:
            self.readers = ()
        self.view.luna_panel.ocr.ready(code)
        focus = False
        if not code:
            self._pending.append(result)
            if self._flush():
                # Keep the current edit (including undo). Otherwise hold the
                # choice for typing, even if a WebSocket frame follows at once.
                self.pinned = True
                focus = True
        if code in (0, 2) and self.view.settings_visible:
            self.view.toggle_settings()
        self.view.reopen()
        if focus and not self.closed and not self.view.luna_inline.live:
            self.view.translation.focus_set()

    def _cancel_ocr(self):
        self._stop_screen()
        job, self.ocr_job = self.ocr_job, None
        if job is not None:
            job.cancel()
            self.view.luna_panel.ocr.ready(2)
            if job.reader is not None:
                self.view.reopen()

    def pause(self, *, cancel_ocr=True):
        if cancel_ocr:
            self._cancel_ocr()
        self._stop()
        self._present()
        return self._flush()

    def select(self, path=None):
        if not self.pause() and (self.dirty or path is not None):
            return False
        # A full recording can never accept the pending frame, even after
        # saving a copy. Keep the queue for an explicitly created new file.
        recording = self._new_recording() if path is None else LunaRecording(Path(path), resume=True)
        self._window_token = self._layout_token = None
        self._use_recording(recording)
        return self._flush()

    def _new_recording(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        name = datetime.now().strftime('Luna-%Y%m%d-%H%M%S-') + uuid4().hex[:8] + '.ocr.json'
        return LunaRecording(self.directory / name)

    def _use_recording(self, recording):
        self.recording = recording
        self._clear_history()
        self.pinned = False
        self.latest = len(recording) - 1
        self._show(self.latest)

    def listen(self, port):
        receiver = LunaReceiver(port)
        if self.receiver is not None or not self._flush():
            return
        if self.recording is None and not self.select():
            return
        self.commit()
        self.view.luna_inline.start()
        self.receiver = receiver
        self._status = 'connecting'
        self._present()
        self._feedback()
        receiver.start()
        if self.view.settings_visible:
            self.view.toggle_settings()

    def save_copy(self, path):
        # Recovery must also work if another program changed the original file.
        self._cancel_ocr()
        self._stop()
        try:
            self.recording = self.recording.copy_to(Path(path))
            self._clear_history()
        finally:
            self._present()
            self._feedback()
        return self._flush()

    def export(self, path):
        if self.pause():
            self.recording.export(Path(path), screen_keys=True)
            return True
        return False

    def close(self):
        if not self.closed and self.pause():
            self.closed = True
            self.view.destroy()
