"""Closing stays responsive with stalled network I/O. No real UI or network."""
from pathlib import Path
import sys
import tempfile
import threading
from email.message import Message
from scriptneko.desktop.drafts import DraftStore
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scriptneko.desktop.controller import OverlayController
from scriptneko.desktop.transport import NativeTransport


class OverlayCloseTests(unittest.TestCase):
    def test_warm_pipe_dispatches_only_show_and_close_and_closes_on_eof(self):
        from io import BytesIO
        from scriptneko.desktop.warm_control import watch
        seen = []
        thread = watch(BytesIO(b'SHOW\nIGNORED\nSHOW\nCLOSE\nSHOW\n'),
                       lambda callback: callback(), lambda: seen.append('show'), lambda: seen.append('close'))
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(seen, ['show', 'show', 'close'])
        seen.clear()
        thread = watch(BytesIO(b''), lambda callback: callback(), lambda: seen.append('show'), lambda: seen.append('close'))
        thread.join(3)
        self.assertEqual(seen, ['close'])

    def test_stalled_parent_pipe_never_blocks_the_launcher_thread(self):
        from scriptneko.adapters.native_launcher import NativeChild, _signal_child
        started, release = threading.Event(), threading.Event()
        stream = Mock()
        def blocked(_command):
            started.set()
            release.wait(3)
            return len(_command)
        stream.write.side_effect = blocked
        child = NativeChild(Mock(stdin=stream), 'synthetic')
        try:
            self.assertTrue(_signal_child(child, b'SHOW\n'))
            self.assertTrue(started.wait(1))
            self.assertTrue(_signal_child(child, b'SHOW\n'))
        finally:
            release.set()

    def test_parent_pipe_is_closed_when_the_child_exits(self):
        from scriptneko.adapters.native_launcher import _reap_control_pipe
        process = Mock(stdin=Mock())
        _reap_control_pipe(process)
        process.wait.assert_called_once_with()
        process.stdin.close.assert_called_once_with()

    def test_pending_prepare_and_show_commands_keep_their_order(self):
        from scriptneko.adapters.native_launcher import NativeChild, _signal_child
        started, release, finished = threading.Event(), threading.Event(), threading.Event()
        sent = []
        stream = Mock()
        def write(command):
            if not sent:
                started.set(); release.wait(3)
            sent.append(command)
            if len(sent) == 2: finished.set()
            return len(command)
        stream.write.side_effect = write
        child = NativeChild(Mock(stdin=stream), 'synthetic')
        try:
            self.assertTrue(_signal_child(child, b'prepare\n'))
            self.assertTrue(started.wait(1))
            self.assertTrue(_signal_child(child, b'SHOW\n'))
            release.set()
            self.assertTrue(finished.wait(2))
            self.assertEqual(sent, [b'prepare\n', b'SHOW\n'])
        finally:
            release.set()

    def test_stream_close_waits_for_reader_without_blocking_ui(self):
        transport = NativeTransport('http://127.0.0.1:1', 'b' * 32, 'synthetic')
        transport.identity = {'project_id': 'synthetic'}
        reading, release, closed = threading.Event(), threading.Event(), threading.Event()
        unsafe_close = []
        headers = Message()
        headers['Content-Type'] = 'text/event-stream'

        def readline(_limit):
            reading.set()
            release.wait(3)
            return b''

        def close():
            if not release.is_set():
                unsafe_close.append(True)
            closed.set()

        transport.opener = Mock(open=Mock(return_value=Mock(status=200, headers=headers,
                                                           readline=readline, close=close)))
        transport.listen(lambda: None, lambda: None, lambda: None)
        try:
            self.assertTrue(reading.wait(1))
            transport.close()
            self.assertTrue(transport.stopped.is_set())
            self.assertFalse(closed.wait(.1), 'HTTP response closed during an active read')
        finally:
            release.set()
            transport.thread.join(3)
        self.assertTrue(closed.wait(1))
        self.assertFalse(unsafe_close)
        self.assertFalse(transport.thread.is_alive())

    def overlay(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        transport = NativeTransport('http://127.0.0.1:1', 'b' * 32, 'synthetic')
        view = Mock()
        overlay = OverlayController(view, transport, DraftStore(Path(temp.name) / 'drafts.json'), Mock())
        return overlay

    def test_blocked_stream_close_does_not_block_window_destruction(self):
        overlay = self.overlay()
        started, release = threading.Event(), threading.Event()
        def blocking_close():
            started.set()
            release.wait(3)
        overlay.transport.stream = Mock(close=blocking_close)
        try:
            overlay.close()
            overlay.view.destroy.assert_called_once()
            self.assertTrue(started.wait(1))
            self.assertFalse(release.is_set())
            overlay.close()
            overlay.view.destroy.assert_called_once()
        finally:
            release.set()

    def test_dirty_close_persists_local_draft_without_waiting_for_network(self):
        overlay = self.overlay()
        overlay.dirty = True
        overlay.entry = {'id':123, 'revision':7, 'project_id':'p', 'document_id':'d'}
        overlay.view.text.return_value = 'unsaved draft'
        overlay.transport.request = Mock(side_effect=AssertionError('must not block close'))
        overlay.close()
        overlay.view.destroy.assert_called_once()
        restored = DraftStore(overlay.drafts.path)
        self.assertEqual(restored.get(123), {'content':'unsaved draft','revision':7})

    def test_close_preserves_inflight_operation_for_idempotent_retry(self):
        overlay = self.overlay()
        overlay.entry = {'id':123, 'revision':7, 'project_id':'p', 'document_id':'d'}
        request = overlay.drafts.begin(overlay.entry, 'A')
        overlay.dirty = True
        overlay.view.text.return_value = 'AB'
        overlay.close()
        restored = DraftStore(overlay.drafts.path)
        self.assertEqual(restored.begin(overlay.entry, 'AB'), request)
        restored.finish(123, 'A', {'success':True, 'entries':[{'id':123,'revision':8,'target_text':'A'}]})
        self.assertEqual(restored.get(123)['content'], 'AB')
        self.assertEqual(restored.get(123)['revision'], 8)

    def test_native_conflict_resolution_keeps_text_until_explicit_choice(self):
        overlay = self.overlay()
        overlay.entry = {'id':123, 'revision':7, 'project_id':'p', 'document_id':'d'}
        overlay.drafts.edit(overlay.entry, 'local')
        overlay.drafts.finish(123, 'local', {'code':'conflict','current':{'id':123,'revision':8,'target_text':'remote'}})
        restored = DraftStore(overlay.drafts.path)
        self.assertEqual(restored.get(123)['content'], 'local')
        restored.resolve(123, True)
        self.assertEqual(restored.begin(overlay.entry, 'local')['expected_revision'], 8)


if __name__ == '__main__':
    unittest.main(verbosity=2)
