# SPDX-License-Identifier: GPL-3.0-only
"""Actual Tk widgets, a local synthetic Luna stream and on-disk recovery."""

from base64 import b64decode
import json
from queue import Queue
import sys
import threading
import time
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(sys.platform != 'win32', reason='Native Windows/Tk overlay')


@pytest.fixture
def overlay(tmp_path, monkeypatch):
    import tkinter as tk
    from scriptneko.desktop.renderer import NativeOverlay
    attributes = tk.Wm.wm_attributes

    def invisible(window, *args):
        if len(args) > 1 and args[0] == '-alpha':
            args = ('-alpha', 0., *args[2:])
        return attributes(window, *args)

    monkeypatch.setattr(tk.Wm, 'attributes', invisible)
    monkeypatch.setattr(tk.Wm, 'wm_attributes', invisible)
    monkeypatch.setattr(tk.Misc, 'focus_force', lambda *_: None)
    monkeypatch.setattr(NativeOverlay, '_raise_layers', lambda *_: None)
    monkeypatch.setattr(NativeOverlay, '_refresh_dictionaries', lambda *_: None)
    with patch('scriptneko.desktop.renderer.NativeTransport', side_effect=AssertionError('project traffic')):
        view = NativeOverlay('', 'luna', luna=True, preferences_root=tmp_path, language='pl',
                             identity=dict(server_id='local', project_id='luna', actor_id=0, project_name='Luna'))
        errors = []
        view.root.report_callback_exception = lambda *exc: errors.append(exc)
        view.controller.directory = tmp_path
        view.root.update()
        try:
            yield view
        finally:
            if not view.controller.closed:
                view.controller._stop()
                view.destroy()
            assert not errors


def pump(view, predicate):
    until = time.monotonic() + 5
    while time.monotonic() < until:
        view.root.update()
        if predicate():
            return
        time.sleep(.01)
    pytest.fail("Native Luna event timed out")


@pytest.fixture
def choices(overlay, monkeypatch):
    """Use a synthetic helper, never open a picker or read the desktop."""
    from scriptneko.desktop.luna_ocr import OcrJob
    requests = []
    monkeypatch.setattr(OcrJob, 'start', lambda job: requests.append(job))
    overlay.ocr_button.invoke()
    overlay.root.update()
    c, panel = overlay.controller, overlay.luna_panel.ocr
    assert overlay.settings_visible and c.recording is None
    assert panel.read.cget('state') == 'disabled' and len(requests) == 1
    job = requests.pop()
    assert job.reader is None
    c._finish_ocr(job, 0, (('windows', 'en-US'), ('tesseract', 'jpn'), ('tesseract', 'jpn_vert')))
    assert panel.selected == ('tesseract', 'jpn') and not requests
    assert c.recording is None and not overlay.hidden
    return panel, requests


def test_shared_overlay_screen_and_luna_recording_history_and_pause(overlay, choices, monkeypatch):
    from unittest.mock import Mock
    panel, _ = choices
    from scriptneko.desktop.screen_feed import ScreenFeed
    monkeypatch.setattr(ScreenFeed, 'start', lambda _: None)
    view, c = overlay, overlay.controller
    panel.live.invoke()
    view.root.update()
    live = c.screen
    assert live and view.hidden and c.ocr_selecting
    live.events.put(('area', (40, 1000, 1000, 60)))
    live.events.put(('active', True))
    live.events.put(('text', 'First line'))
    pump(view, lambda: c.index == 0)
    assert live.selected.is_set() and not view.hidden and not view.settings_visible
    assert json.loads(c.recording.path.read_bytes())['entries'][0]['text'] == 'First line'
    assert not c.recording.translation(0)
    view.translation_display.event_generate('<ButtonPress-1>', x=5, y=12)
    view.root.update()
    assert view.edit_mode and not view.translation.tag_ranges('sel')
    view.translation.replace('1.0', 'end-1c', 'Pierwsza')
    live.events.put(('text', 'Next'))
    pump(view, lambda: c.latest == 1)
    assert view.text() == 'Pierwsza' and c.index == 0
    assert c.recording.translation(0) == 'Pierwsza'
    shortcut(view, '<Return>')
    assert c.index == 1
    receiver = Mock(events=Queue())
    monkeypatch.setattr('scriptneko.desktop.luna_controller.LunaReceiver', lambda _: receiver)
    c.listen(2333)
    receiver.events.put(('line', 'First line'))
    pump(view, lambda: c.index == 0)
    assert c.screen is live and view.luna_inline.text() == 'Pierwsza'
    assert list(c._history) == [0, 1, 0] and len(c.recording) == 2
    assert c.revisit(-1) and view.luna_inline.text() == 'Next'
    assert c.revisit(1) and view.luna_inline.text() == 'Pierwsza'
    assert c.pause() and live.stopped.is_set() and c.screen is None
    live.events.put(('text', 'stale'))
    view.root.update()
    assert len(c.recording) == 2


def test_shared_overlay_saved_layout_controls_and_switch(overlay, choices, monkeypatch):
    from io import BytesIO
    from unittest.mock import Mock
    from scriptneko.desktop.screen_feed import ScreenFeed
    monkeypatch.setattr(ScreenFeed, 'start', lambda _: None)
    view, c = overlay, overlay.controller
    panel, _ = choices
    panel.area_buttons['open'].invoke()
    view.root.update()
    live = c.screen
    assert live.saved and view.hidden
    first, second = (0, 1000, 700, 100), (50, 300, 500, 60)
    live.events.put(('area', first))
    live.events.put(('reader', (('tesseract', 'jpn_vert'), 3)))
    live.events.put(('layout', (first, (first, second))))
    pump(view, lambda: len(live.areas) == 2)
    assert panel.selected == live.reader == ('tesseract', 'jpn_vert')
    assert panel.style.current() == 1 and panel.ignore_ruby.get()
    assert not view.hidden
    assert view.collapse_header_var.get()
    monkeypatch.setattr(view.root, 'winfo_pointerxy', lambda: (-5000, -5000))
    view._collapse_header()
    assert not view.header_expanded
    monkeypatch.setattr(view.root, 'winfo_pointerxy',
                        lambda: (view.root.winfo_rootx()+18, view.root.winfo_rooty()+80))
    view._watch_header_pointer()
    assert view.header_expanded
    view.luna_inline.show_region()
    view.root.update()
    border = view.luna_inline.outline
    assert border.winfo_width() == first[2]+4 and border.winfo_height() == first[3]+4
    view._finish_drag()
    assert view.luna_inline.outline is None and not border.winfo_exists()
    panel.open()
    view.root.update()
    live._process = Mock(stdin=BytesIO())
    assert panel.area_buttons['next'].winfo_manager() == 'grid'
    assert '1/2' in panel.area_buttons['next'].cget('text')
    panel.area_buttons['next'].invoke()
    assert view.hidden and c.ocr_selecting and live._process.stdin.getvalue() == bytes((3,))
    live.events.put(('layout', (second, (first, second))))
    live.events.put(('configured', None))
    live.events.put(('text', 'Next choice'))
    pump(view, lambda: c.index == 0)
    assert not view.hidden and not c.ocr_selecting and live.current == second
    assert '2/2' in panel.area_buttons['next'].cget('text')
    assert view.luna_inline.text() == 'Next choice'
    assert c.pause()


def test_game_layout_round_trip_and_recording_boundary(overlay, choices, monkeypatch):
    from io import BytesIO
    from unittest.mock import Mock
    from scriptneko.desktop.screen_feed import ScreenFeed
    monkeypatch.setattr(ScreenFeed, 'start', lambda _: None)
    view, c = overlay, overlay.controller
    family = view.font_family_var.get()
    first, other, layout = b'a'*64, b'b'*64, b'c'*64
    box = (0, 1000, 700, 100)

    def show(window, preset, text):
        assert c.toggle_screen(c.readers[0], saved=bool(preset))
        live = c.screen
        live.events.put(('area', box))
        live.events.put(('game', (window, preset)))
        live.events.put(('style', (22, 80, 34, 90, family)))
        live.events.put(('layout', (box, (box,))))
        live.events.put(('text', text))
        pump(view, lambda: c.entry and c.entry['source_text'] == text)
        assert live.selected.is_set()
        return live

    live = show(first, None, 'First line')
    assert view.settings['background_opacity'] == 34 and view.settings['font_size'] == 22
    live._process = Mock(stdin=BytesIO())
    assert c.configure_screen('save')
    assert live._process.stdin.getvalue() == bytes([5, 22, 80, 34, 90, len(family.encode())]) + family.encode()
    live.events.put(('saved', layout))
    live.events.put(('configured', None))
    pump(view, lambda: not live.configuring)
    assert c.pause()
    original = c.recording
    show(first, layout, 'Same recording')
    assert c.pause() and c.recording is original and len(original) == 2
    show(other, layout, 'Second window')
    second = c.recording
    assert second is not original and len(second) == 1 and len(original) == 2
    assert c.pause()
    show(other, first, 'New layout')
    assert c.recording is not second and len(c.recording) == len(second) == 1
    assert c.pause() and original.source(1) == 'Same recording'


@pytest.mark.parametrize('stop_immediately', [True, False])
def test_ocr_switch_does_not_mix_queued_lines_on_disk_error(overlay, choices, monkeypatch, stop_immediately):
    from scriptneko.desktop.screen_feed import ScreenFeed
    monkeypatch.setattr(ScreenFeed, 'start', lambda _: None)
    c = overlay.controller
    assert c.select()
    c._pending.append('Previous game')
    assert c._flush()
    old = c.recording
    c._window_token = b'a'*64
    assert c.toggle_screen(c.readers[0])
    live = c.screen
    live.events.put(('area', (0, 1000, 700, 100)))
    live.events.put(('game', (b'b'*64, None)))
    live.events.put(('text', 'Next game'))
    with patch.object(c, '_new_recording', side_effect=OSError('full')):
        if stop_immediately:
            c.pause()
        else:
            c._screen_events()
    assert c.screen is None and not c._pending
    assert c.recording is old and len(old) == 1 and old.source(0) == 'Previous game'


def test_screen_review_requires_manual_confirmation_and_respects_history(overlay, choices, monkeypatch):
    from scriptneko.desktop.screen_feed import ScreenFeed
    panel, _ = choices
    monkeypatch.setattr(ScreenFeed, 'start', lambda _: None)
    view, c = overlay, overlay.controller
    panel.style.current(1)
    panel.ignore_ruby.set(True)
    panel.live.invoke()
    view.root.update()
    live = c.screen
    assert live and live.mode == 3
    live.events.put(('area', (40, 1000, 1000, 60)))
    live.events.put(('active', True))
    live.events.put(('text', '今日は学校から駅まで歩く。'))
    pump(view, lambda: c.index == 0)
    view.luna_inline.begin()
    view.translation.replace('1.0', 'end-1c', 'Idę na stację')
    shortcut(view, '<Return>')
    live.events.put(('text', '今日は学校から択まで歩く。'))
    pump(view, lambda: c.index == 1)
    assert not c.recording.translation(1)
    assert view.luna_inline.review.winfo_manager()
    with patch('scriptneko.desktop.luna_inline.messagebox.askyesno', return_value=False) as prompt:
        view.luna_inline.review.invoke()
        assert prompt.call_args.kwargs['default'] == 'no'
        assert 'Idę na stację' in prompt.call_args.args[1] and not c.recording.translation(1)
    with patch('scriptneko.desktop.luna_inline.messagebox.askyesno', return_value=True):
        view.luna_inline.review.invoke()
    assert c.recording.translation(1) == c.recording.translation(0) == 'Idę na stację'
    assert c.recording.source(0) != c.recording.source(1)
    view.prev_button.invoke()
    assert c.index == 0
    view.next_button.invoke()
    assert c.index == 1
    assert c.pause()


def test_ocr_language_selection_persists_and_result_is_ready_to_edit(overlay, choices):
    panel, requests = choices
    view, c = overlay, overlay.controller
    panel.languages.current(2)
    panel.languages.event_generate('<<ComboboxSelected>>')
    view.root.update()
    view.root.geometry('330x500')
    view.root.update()
    assert 'jpn_vert' in panel.languages.get() and panel.title.winfo_width() <= 330
    assert panel.title.winfo_height() >= panel.title.winfo_reqheight()
    panel.read.invoke()
    assert c.ocr_selecting and view.hidden and view.root.state() == 'withdrawn'
    assert len(requests) == 1 and requests[0].reader == ('tesseract', 'jpn_vert')
    assert c.receiver is None and len(c.recording) == 0
    view.reopen()
    assert view.hidden and not c.start_ocr()
    job = requests.pop()
    c.dispatch(lambda: c._finish_ocr(job, 0, '選択肢'))
    pump(view, lambda: not c.ocr_selecting)
    assert not view.hidden and not view.settings_visible and c.pinned
    assert view.source_text == '選択肢' and c.recording.source(0) == '選択肢'
    c._pending.append('From Luna')
    assert c._flush() and view.source_text == '選択肢'
    view.translation.insert('1.0', 'Opcja')
    shortcut(view, '<Control-Return>')
    assert c.recording.translation(0) == 'Opcja' and view.source_text == 'From Luna'
    view.ocr_button.invoke()
    assert not requests and panel.selected == ('tesseract', 'jpn_vert')
    panel.read.invoke()
    c._finish_ocr(requests.pop(), 0, '選択肢')
    assert len(c.recording) == 2 and view.text() == 'Opcja'


def test_ocr_keeps_edit_and_stream_in_same_recording(overlay, choices):
    from unittest.mock import Mock
    panel, requests = choices
    c, view = overlay.controller, overlay
    assert c.select()
    view.toggle_settings()
    c._pending.append('Original A')
    assert c._flush()
    receiver = c.receiver = Mock(events=Queue())
    view._enter_edit_mode()
    view.translation.insert('1.0', 'Szkic')
    view.ocr_button.invoke()
    panel.read.invoke()
    assert c.pinned and c.ocr_selecting and c.recording.translation(0) == 'Szkic'
    receiver.events.put(('line', 'Original B'))
    pump(view, lambda: len(c.recording) == 2)
    c._finish_ocr(requests.pop(), 0, '選択肢')
    assert view.source_text == 'Original A' and view.text() == 'Szkic'
    assert c.pinned and c.receiver is receiver and not view.hidden
    entries = json.loads(c.recording.path.read_bytes())['entries']
    assert [row['text'] for row in entries] == ['Original A', 'Original B', '選択肢']
    assert entries[0]['translation'] == 'Szkic'
    shortcut(view, '<Control-Return>')
    assert view.source_text == '選択肢'
    shortcut(view, '<Alt-Left>')
    assert view.source_text == 'Original B'


def test_ocr_pause_and_new_recording_discard_late_results(overlay, choices):
    panel, requests = choices
    c = overlay.controller
    panel.read.invoke()
    old = c.recording
    job = requests.pop()
    assert c.pause() and not overlay.hidden and job._cancel.is_set()
    c._finish_ocr(job, 0, 'Too late')
    assert len(old) == 0
    panel.read.invoke()
    stale = requests.pop()
    assert c.select() and stale._cancel.is_set()
    c._finish_ocr(stale, 0, 'Stale')
    assert old is not c.recording and len(old) == len(c.recording) == 0


def test_ocr_stream_ending_does_not_cancel_or_lose_the_choice(overlay, choices, tmp_path):
    from unittest.mock import Mock
    panel, requests = choices
    c = overlay.controller
    assert c.select()
    receiver = c.receiver = Mock(events=Queue())
    panel.read.invoke()
    receiver.events.put(('line', 'Last line'))
    receiver.events.put(('status', 'stopped'))
    pump(overlay, lambda: c.receiver is None)
    assert c.ocr_selecting and c.recording.source(0) == 'Last line'
    # A writer conflict must keep the selection queued for recovery.
    c.recording.path.write_bytes(b'changed elsewhere')
    c._finish_ocr(requests.pop(), 0, 'Option A')
    assert not overlay.hidden and len(c.recording) == 1
    assert overlay.status_label.cget('text') == overlay.tr('native.lunaCaptureError')
    assert c.save_copy(tmp_path / 'recovered.ocr.json')
    assert c.recording.source(1) == 'Option A'


def test_ocr_missing_reader_timeout_and_cancel_never_append_text(overlay, choices):
    panel, requests = choices
    c = overlay.controller
    for code, key in [(3, 'native.lunaOcrEmpty'), (5, 'native.lunaOcrWindow'),
                      (6, 'native.lunaOcrTimeout'), (4, 'native.lunaOcrMissing')]:
        panel.read.invoke()
        c._finish_ocr(requests.pop(), code, None)
        assert panel.info.cget('text') == overlay.tr(key) and not overlay.hidden
        assert len(c.recording) == 0 and not c.ocr_selecting
    assert not c.readers and panel.read.cget('state') == 'disabled'
    panel.refresh.invoke()
    c._finish_ocr(requests.pop(), 0, ())
    assert not c.readers and not c.start_ocr(('windows', 'not-installed'))
    panel.refresh.invoke()
    c._finish_ocr(requests.pop(), 0, (('windows', 'pl'),))
    panel.read.invoke()
    c._finish_ocr(requests.pop(), 2, None)
    assert not overlay.hidden and not overlay.settings_visible and not c.recording


def test_luna_screen_export_explains_ambiguous_line_numbers(overlay, tmp_path):
    c = overlay.controller
    assert c.select()
    c._pending.extend(['行く', '行 く'])
    assert c._flush()
    overlay.translation.insert('1.0', 'Idę')
    path = tmp_path / 'ambiguity.snocr'
    with patch('scriptneko.desktop.luna_panel.messagebox.showerror') as error:
        assert not overlay.luna_panel._run(lambda: c.export(path))
    assert not path.exists()
    assert error.call_args.args[1] == overlay.tr('native.lunaSpacing', dict(first=1, second=2))
    c.navigate(-1)
    overlay.translation.insert('1.0', 'Idę')
    assert c.export(path) and len(path.read_bytes().splitlines()) == 3


def test_capture_while_typing_and_export(overlay, tmp_path):
    from websockets.sync.server import serve
    messages = Queue()
    paths = []

    def send(stream):
        paths.append(stream.request.path)
        while (value := messages.get(timeout=12)) is not None:
            stream.send(value)

    view, panel, c = overlay, overlay.luna_panel, overlay.controller
    assert view.settings_visible and c.recording is None and panel.port.get() == '2333'
    with serve(send, '127.0.0.1', 0, close_timeout=.2) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            panel.port.set(str(server.socket.getsockname()[1]))
            panel._toggle()
            assert not view.settings_visible
            pump(view, lambda: view.source_text == view.tr('native.lunaListening'))
            assert len(c.recording) == 0
            messages.put(' 行く　')
            pump(view, lambda: c.index == 0)
            assert paths == ['/api/ws/text/origin']
            path = c.recording.path
            assert view.source_text == '行く' and view.text() == ''
            assert json.loads(path.read_bytes())['entries'][0]['text'] == '行く'
            view._enter_edit_mode()
            view.translation.insert('1.0', 'Idę')
            messages.put('行くな')
            messages.put('行くな')
            messages.put('見て！')
            pump(view, lambda: len(c.recording) == 3)
            assert c.index == 0 and view.source_text == '行く' and view.text() == 'Idę'
            assert json.loads(path.read_bytes())['entries'][0]['translation'] == 'Idę'
            assert view._commit_translation(None) == 'break'
            assert c.index == 2 and view.text() == '' and view.source_text == '見て！'
            view.navigate(-1)
            view.translation.insert('1.0', 'Nie idź!')
            view.root.update()
            assert c.recording.translation(1) == 'Nie idź!'
            view._commit_translation(None)
            messages.put('行く')
            pump(view, lambda: c.index == 0)
            assert view.text() == 'Idę' and len(c.recording) == 3
            patch_path = tmp_path / 'Demo.snocr'
            assert c.export(patch_path)
            assert c.receiver is None
            header, a, b = patch_path.read_bytes().splitlines()
            assert header == b'ScriptNekoOCR/1'
            assert [b64decode(row.split(b'\t')[1]).decode() for row in (a, b)] == ['Idę', 'Nie idź!']
            assert c.select() and c.index == -1 and view.text() == ''
            assert c.select(path) and c.index == 2
            c.navigate(-1)
            assert view.text() == 'Nie idź!'
        finally:
            messages.put(None)
            server.shutdown()
            thread.join(3)


def test_closed_stream_points_to_the_port_without_recording_status(overlay, monkeypatch):
    from scriptneko.desktop import luna_receiver
    from websockets.sync.server import serve
    monkeypatch.setattr(luna_receiver, '_RETRY_DELAYS', ())
    with serve(lambda ws: None, '127.0.0.1', 0, close_timeout=.2) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            c = overlay.controller
            c.listen(server.socket.getsockname()[1])
            pump(overlay, lambda: c.receiver is None)
            assert overlay.status_label.cget('text') == overlay.tr('native.lunaCheckApi')
            assert len(c.recording) == 0 and not overlay.text()
        finally:
            server.shutdown()
            thread.join(3)


def test_luna_welcome_connects_in_one_click_and_retries_with_no_project(overlay, monkeypatch):
    from unittest.mock import Mock

    view, quick, c = overlay, overlay.luna_inline, overlay.controller
    receiver = Mock(events=Queue())
    connect = Mock(return_value=receiver)
    monkeypatch.setattr('scriptneko.desktop.luna_controller.LunaReceiver', connect)
    assert quick.home.winfo_ismapped() and quick.connect.winfo_ismapped()
    assert not view.settings_scroller.winfo_ismapped() and not view.luna_panel.input.winfo_viewable()
    assert not c.recording and c.receiver is None
    for geometry in ('330x300', '1560x900'):
        view.root.geometry(geometry)
        view.root.update()
        assert quick.intro.winfo_height() == quick.intro.winfo_reqheight()
        assert quick.connect.winfo_height() == quick.connect.winfo_reqheight()
        assert quick.connect.winfo_rooty() + quick.connect.winfo_height() <= view.root.winfo_rooty() + view.root.winfo_height()
    quick.connect.invoke()
    view.root.update()
    connect.assert_called_once_with(2333)
    assert not view.settings_visible and c.receiver is receiver
    assert not view.source_container.winfo_ismapped()
    assert quick.text() == view.tr('hook.statusConnecting')
    receiver.events.put(('status', 'stopped'))
    pump(view, lambda: c.receiver is None)
    assert quick.home.winfo_ismapped() and quick.intro.cget('text') == view.tr('native.lunaRetry')
    view.gear_button.invoke()
    view.root.update()
    assert view.settings_visible and view.luna_panel.input.winfo_viewable()
    assert not quick.home.winfo_ismapped()


def test_luna_one_surface_preserves_source_hover_and_pending_text(overlay, monkeypatch):
    from unittest.mock import Mock
    from scriptneko.desktop import luna_inline

    view, quick, c = overlay, overlay.luna_inline, overlay.controller
    receiver = Mock(events=Queue())
    monkeypatch.setattr('scriptneko.desktop.luna_controller.LunaReceiver', lambda _: receiver)
    quick.connect.invoke()
    receiver.events.put(('line', '行く'))
    pump(view, lambda: c.index == 0)
    field = view.translation
    assert quick.text() == '行く' and not view.text()
    assert view.status_label.cget('text') == view.tr('native.lunaClick')
    assert not view.source_container.winfo_ismapped()
    box = view.translation_container
    before = (box.winfo_rootx(), box.winfo_rooty(), box.winfo_width())
    view.translation_display.event_generate('<ButtonPress-1>', x=30, y=12)
    view.root.update()
    assert view.edit_mode and quick.done.winfo_ismapped()
    assert field.get('sel.first', 'sel.last') == '行く'
    assert before == (field.winfo_rootx(), field.winfo_rooty(), field.winfo_width())
    assert c.save_now() and not c.recording.translation(0)
    shortcut(view, '<Escape>')
    assert not view.edit_mode and not c.recording.translation(0) and view.text() == ''
    view.input_shield.event_generate('<ButtonPress-1>', x=30, y=12)
    view.root.update()
    assert field.get('sel.first', 'sel.last') == '行く'
    receiver.events.put(('line', '見て'))
    pump(view, lambda: c.latest == 1)
    assert c.index == 0 and not c.recording.translation(0)
    field.replace('sel.first', 'sel.last', 'Idę')
    view.root.update()
    disk = json.loads(c.recording.path.read_bytes())['entries']
    assert disk[0]['translation'] == 'Idę' and disk[0]['text'] == '行く'
    assert disk[1]['text'] == '見て' and 'translation' not in disk[1]
    shortcut(view, '<Return>')
    assert not view.edit_mode and c.index == 1 and quick.text() == '見て'
    receiver.events.put(('line', '行く'))
    pump(view, lambda: c.index == 0)
    assert quick.text() == 'Idę' and view.status_label.cget('text') == view.tr('native.lunaEdit')
    x, y = box.winfo_rootx() + 40, box.winfo_rooty() + 15
    now = [1.]
    monkeypatch.setattr(luna_inline, 'time', Mock(monotonic=lambda: now[0]))
    quick.pointer(x, y)
    now[0] += .35
    quick.pointer(x, y)
    assert quick.label.cget('text') == '行く'
    assert quick.tooltip.state() != 'withdrawn' and not view.edit_mode
    quick.pointer(0, 0)
    assert quick.tooltip.state() == 'withdrawn'
    view.translation_display.event_generate('<ButtonPress-1>', x=30, y=12)
    assert field.get('sel.first', 'sel.last') == 'Idę'
    field.replace('sel.first', 'sel.last', 'Czekaj')
    shortcut(view, '<Shift-Return>')
    field.insert('end-1c', 'na mnie')
    view.root.update()
    quick.done.invoke()
    assert c.recording.translation(0) == 'Czekaj\nna mnie'
    assert c.recording.source(0) == '行く'
    assert not view.edit_mode and not c.pinned


@pytest.mark.parametrize('route', ['field', 'display', 'shield'])
def test_luna_focus_and_wheel_keep_the_line_visible(overlay, monkeypatch, route):
    from unittest.mock import Mock

    view, quick, c = overlay, overlay.luna_inline, overlay.controller
    receiver = Mock(events=Queue())
    monkeypatch.setattr('scriptneko.desktop.luna_controller.LunaReceiver', lambda _: receiver)
    quick.connect.invoke()
    view.root.update()
    field = view.translation
    surface = view.translation_display if route == 'display' else view.input_shield

    def activate():
        if route == 'field':
            field.event_generate('<FocusIn>')
        else:
            surface.event_generate('<MouseWheel>', delta=-120)
        view.root.update()

    # A connection message is preview-only. A stray wheel or focus event
    # must not hide that message behind an empty editor.
    activate()
    assert not view.edit_mode and view.translation_display.winfo_ismapped()
    receiver.events.put(('line', '行く'))
    pump(view, lambda: c.index == 0)
    activate()
    assert view.edit_mode and field.winfo_ismapped() and quick.done.winfo_ismapped()
    assert field.get('sel.first', 'sel.last') == '行く'
    assert c.save_now() and not c.recording.translation(0)
    field.tk.call('tk::TextInsert', field._w, 'Id')
    view.root.update()
    # Windows delivers FocusIn after a click. It must not reselect the
    # draft and make the next keystroke overwrite the start of the line.
    field.event_generate('<FocusIn>')
    view.input_shield.event_generate('<MouseWheel>', delta=120)
    field.tk.call('tk::TextInsert', field._w, 'ę')
    view.root.update()
    assert view.text() == c.recording.translation(0) == 'Idę'
    shortcut(view, '<Return>')
    assert not view.edit_mode and quick.text() == 'Idę' and not c.pinned


def test_luna_first_keystroke_and_lost_focus_keep_the_visible_pair(overlay, monkeypatch):
    from unittest.mock import Mock

    view, quick, c = overlay, overlay.luna_inline, overlay.controller
    receiver = Mock(events=Queue())
    monkeypatch.setattr('scriptneko.desktop.luna_controller.LunaReceiver', lambda _: receiver)
    quick.connect.invoke()
    receiver.events.put(('line', 'Original'))
    pump(view, lambda: c.index == 0)
    view.translation_display.event_generate('<ButtonPress-1>', x=30, y=12)
    field = view.translation
    # Tk's real default key handler. It must replace the entire selection.
    field.tk.call('tk::TextInsert', field._w, 'Ł')
    view.root.update()
    assert view.text() == c.recording.translation(0) == 'Ł'
    receiver.events.put(('line', 'Second'))
    pump(view, lambda: c.latest == 1)
    assert quick.text() == 'Ł'
    monkeypatch.setattr(view.root, 'focus_get', lambda: None)
    quick.blur()
    assert c.index == 1 and not c.pinned and not view.edit_mode
    assert quick.text() == 'Second' and not c.recording.translation(1)
    receiver.events.put(('line', 'Original'))
    pump(view, lambda: c.index == 0)
    quick.begin()
    field.delete('sel.first', 'sel.last')
    shortcut(view, '<Return>')
    assert quick.text() == 'Original' and not c.recording.translation(0)
    assert not c.pinned and not view.edit_mode
    assert 'translation' not in json.loads(c.recording.path.read_bytes())['entries'][0]
    quick.begin()
    field.replace('sel.first', 'sel.last', 'Original')
    shortcut(view, '<Return>')
    assert not c.pinned and c.recording.translation(0) == 'Original'
    quick.begin()
    shortcut(view, '<Alt-Left>')
    assert field.get('sel.first', 'sel.last') == view.source_text == 'Second'
    shortcut(view, '<Return>')
    assert c.index == 0 and not c.recording.translation(1)


def test_save_copy_recovers_external_change_and_queued_original(overlay, tmp_path):
    view, c = overlay, overlay.controller
    assert c.select()
    c._pending.append('最初')
    assert c._flush()
    original = c.recording.path
    original.write_bytes(b'changed elsewhere')
    view.translation.insert('1.0', 'Pierwsza')
    c._pending.append('次')
    assert not c._flush()
    assert not c.next_untranslated() and not c.revisit(-1)
    assert c.index == 0 and view.text() == 'Pierwsza'
    c.close()
    assert c.dirty and not c.closed and view.text() == 'Pierwsza'
    assert not c.select()
    target = tmp_path / 'recovered.ocr.json'
    assert c.save_copy(target)
    assert original.read_bytes() == b'changed elsewhere'
    assert c.recording.translation(0) == 'Pierwsza' and c.recording.source(1) == '次'
    assert c.select(target) and len(c.recording) == 2
    c.close()
    assert c.closed


def shortcut(view, binding):
    # Invoke the exact Tk binding via a virtual event so the invisible test
    # never has to steal global keyboard focus from another window.
    field = view.translation
    command = field.bind(binding)
    assert command
    field.bind('<<LunaTestKey>>', command)
    field.event_generate('<<LunaTestKey>>')
    view.root.update()


def test_history_preserves_real_repeats_and_shares_one_edit(overlay, tmp_path):
    view, panel, c = overlay, overlay.luna_panel, overlay.controller
    assert c.select()
    c._pending.extend(['A', 'B', '  A ', '   ', 'C'])
    assert c._flush() and c.index == 2 and len(c.recording) == 3
    assert panel.buttons[6].invoke() == 'break'
    view.root.update()
    assert not view.settings_visible and view.source_text == 'A'
    assert '3/4' in view.status_label.cget('text')
    view.translation.insert('1.0', 'Witaj')
    shortcut(view, '<Alt-Left>')
    assert view.source_text == 'B' and view.text() == ''
    shortcut(view, '<Alt-Left>')
    assert view.source_text == 'A' and view.text() == 'Witaj'
    assert not c.revisit(-1)
    shortcut(view, '<Alt-Right>')
    assert view.source_text == 'B'
    view.translation.insert('1.0', 'Dobrze')
    c._pending.extend(['D', 'A'])
    assert c._flush()
    assert c.pinned and view.source_text == 'B' and view.text() == 'Dobrze'
    shortcut(view, '<Alt-Right>')
    assert view.source_text == 'A' and view.text() == 'Witaj'
    assert '3/6' in view.status_label.cget('text')
    shortcut(view, '<Control-Return>')
    assert not c.pinned and not c.can_revisit(1)
    shortcut(view, '<Alt-Left>')
    assert view.source_text == 'D'
    view.navigate(-1)
    assert view.source_text == 'C'
    view.navigate(-1)
    assert view.source_text == 'B'
    # The unique rows are not a timeline. Re-enter at the newest occurrence.
    shortcut(view, '<Alt-Left>')
    assert view.source_text == 'A' and not c.can_revisit(1)
    saved = c.recording.path
    entries = json.loads(saved.read_bytes())['entries']
    assert [row['text'] for row in entries] == ['A', 'B', 'C', 'D']
    assert [row.get('translation') for row in entries] == ['Witaj', 'Dobrze', None, None]
    assert c.save_copy(tmp_path / 'copy.ocr.json') and not c.can_revisit(-1)
    c._pending.extend(['A', 'D'])
    assert c._flush() and c.can_revisit(-1)
    assert c.select(saved) and not c.can_revisit(-1) and not c.can_revisit(1)
    assert c.index == 3 and not c.revisit(-1)


def test_next_untranslated_wraps_and_skips_saved_lines(overlay):
    view, panel, c = overlay, overlay.luna_panel, overlay.controller
    assert c.select() and panel.untranslated.cget('state') == 'disabled'
    c._pending.extend(['一', '二', '三', '四'])
    assert c._flush() and c.index == 3
    c.recording.save(1, 'dwa')
    assert panel.untranslated.invoke() == 'break'
    view.root.update()
    assert not view.settings_visible and c.pinned and c.index == 0
    view.translation.insert('1.0', 'jeden')
    shortcut(view, '<Control-Down>')
    assert c.index == 2 and c.recording.translation(0) == 'jeden'
    view.translation.insert('1.0', 'trzy')
    shortcut(view, '<Control-Down>')
    assert c.index == 3 and c.recording.translation(2) == 'trzy'
    view.translation.insert('1.0', 'cztery')
    shortcut(view, '<Control-Down>')
    assert c.index == 3 and c.recording.translated_count == 4
    assert view.text() == 'cztery' and panel.untranslated.cget('state') == 'disabled'
    assert view.status_label.cget('text') == view.tr('native.lunaNoOtherBlank')
    view.translation.delete('1.0', 'end')
    view.root.update()
    assert c.recording.translation(3) == '' and panel.untranslated.cget('state') == 'normal'
    view.navigate(-1)
    shortcut(view, '<Control-Down>')
    assert c.index == 3 and view.text() == ''


def test_history_eviction_keeps_the_edited_line_and_does_not_invent_an_occurrence(overlay):
    c = overlay.controller
    assert c.select()
    c._pending.extend(['A', 'B'])
    assert c._flush() and c.revisit(-1)
    overlay.translation.insert('1.0', 'A!')
    c._pending.extend(['C'] * c.HISTORY_LIMIT)
    assert c._flush()
    assert len(c._history) == c.HISTORY_LIMIT
    assert not c.can_revisit(-1) and overlay.text() == 'A!'
    assert c.revisit(1) and overlay.source_text == 'C'
    assert not c.can_revisit(-1)
    assert c.revisit(1) and overlay.source_text == 'C'
    assert c.recording.translation(0) == 'A!' and len(c.recording) == 3
    assert c.select() and not c.can_revisit(-1) and not c.can_revisit(1)


def test_invalid_port_never_opens_socket_or_recording(overlay):
    with patch('scriptneko.desktop.luna_controller.LunaReceiver', side_effect=AssertionError):
        for port in ['-1', '65536', '', '0', '192.168.1.1', 'a', '１']:
            overlay.luna_panel.port.set(port)
            overlay.luna_panel._toggle()
            assert overlay.controller.recording is None


def test_new_recording_keeps_queued_line_if_previous_recording_reached_limit(overlay, monkeypatch):
    from scriptneko.services import ocr_patch
    monkeypatch.setattr(ocr_patch, 'MAX_ENTRIES', 1)
    c = overlay.controller
    assert c.select()
    initial = c.recording.path
    c._pending.extend(['行く', '行くな'])
    assert not c._flush()
    assert not c.pause()
    assert c.select()
    assert c.recording.path != initial
    assert c.index == 0 and c.recording.source(0) == '行くな'
    assert json.loads(initial.read_bytes())['entries'][0]['text'] == '行く'
    assert not c._pending


def test_resume_paints_both_layers_without_waiting_for_new_frame(overlay, tmp_path):
    from scriptneko.desktop.luna_recording import LunaRecording
    from scriptneko.desktop.windows import KEY_COLOR

    recording = LunaRecording(tmp_path / 'resume.ocr.json')
    recording.save(recording.capture('今夜の星空は、いつもより美しい。'), 'Dzisiaj gwiazdy świecą jaśniej.')
    view = overlay
    assert view.settings_visible
    with patch('scriptneko.desktop.luna_panel.filedialog.askopenfilename', return_value=str(recording.path)):
        view.luna_panel.buttons[0].invoke()
    assert not view.settings_visible and view.controller.receiver is None
    assert view.source_text == recording.source(0) and view.text() == recording.translation(0)

    def painted(photo):
        if not photo:
            return False
        # Non-null PhotoImages can contain nothing but the transparency key.
        foreground = photo.tk.call(str(photo), 'data', '-from', 0, 0,
                                   min(350, photo.width()), min(125, photo.height()))
        return any(color.lower() != KEY_COLOR.lower()
                   for row in photo.tk.splitlist(foreground) for color in photo.tk.splitlist(row))

    pump(view, lambda: painted(view.source_photo) and painted(view.translation_photo))
    view.translation.delete('1.0', 'end')
    view.root.update()
    view._commit_translation(None)
    assert view.text() == '' and view.controller.recording.translation(0) == ''
    assert 'translation' not in json.loads(recording.path.read_bytes())['entries'][0]
