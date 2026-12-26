# SPDX-License-Identifier: GPL-3.0-only
"""Standalone Luna launch is independent of every authenticated project."""
from io import BytesIO, StringIO
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from scriptneko import desktop
from scriptneko.desktop import launcher


ROOT = Path(__file__).resolve().parents[1]


def test_luna_launch_rejects_mixed_authority_and_uses_no_device(monkeypatch, tmp_path):
    renderer = SimpleNamespace(NativeOverlay=Mock())
    windows = SimpleNamespace(_enable_dpi_awareness=Mock(), _window_with_title=Mock(return_value=None),
                              _acquire_single_instance=Mock(return_value=True))
    monkeypatch.setattr(desktop, 'renderer', renderer, raising=False)
    monkeypatch.setattr(desktop, 'windows', windows, raising=False)
    monkeypatch.setitem(sys.modules, 'scriptneko.desktop.renderer', renderer)
    monkeypatch.setitem(sys.modules, 'scriptneko.desktop.windows', windows)
    monkeypatch.setattr(launcher, 'os', SimpleNamespace(name='nt', environ={}))
    monkeypatch.setenv('SCRIPTNEKO_DATA_DIR', str(tmp_path))
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=BytesIO()))
    monkeypatch.setattr(sys, 'stderr', StringIO())
    with patch.object(launcher, 'NativeTransport', side_effect=AssertionError('Project transport')) as transport, \
         patch.object(launcher, 'Preferences') as preferences, patch('scriptneko.desktop.warm_control.watch') as watch:
        for extra, token in [
            (['--project-id', '1'*32], ''),
            (['--import-preferences', 'old.json'], ''),
            (['--start-hidden'], ''),
            (['--language', 'zz-ZZ'], ''),
            ([], 'synthetic-device-token'),
        ]:
            launcher.os.environ.update(SCRIPTNEKO_DEVICE_TOKEN=token, SCRIPTNEKO_NATIVE_WARM_PIPE='1')
            with pytest.raises(SystemExit) as error:
                launcher.main(['--luna', *extra])
            assert error.value.code == 2
        assert 'synthetic-device-token' not in sys.stderr.getvalue()
        renderer.NativeOverlay.assert_not_called()
        preferences.assert_not_called()
        watch.assert_not_called()
        windows._enable_dpi_awareness.assert_not_called()

        launcher.os.environ.clear()
        launcher.main(['--luna', '--language', 'pl'])
        overlay = renderer.NativeOverlay.return_value
        overlay.run.assert_called_once_with()
        _, kwargs = renderer.NativeOverlay.call_args
        assert kwargs['luna'] and kwargs['language'] == 'pl' and kwargs['transport'] is None
        assert not kwargs['warm_reopen'] and not kwargs['start_hidden']
        assert kwargs['identity'] == dict(server_id='local', project_id='luna', actor_id=0, project_name='Luna')
        assert 'authenticated' not in kwargs['startup'].events
        watch.assert_not_called()

        launcher.os.environ['SCRIPTNEKO_NATIVE_WARM_PIPE'] = '1'
        launcher.main(['--luna', '--language', 'pl'])
        watch.assert_called_once_with(sys.stdin.buffer, overlay.controller.dispatch, overlay.reopen, overlay.close)
        assert overlay.run.call_count == 2
        transport.assert_not_called()


@pytest.mark.skipif(os.name != 'nt', reason='Actual native Windows Tk renderer')
def test_real_luna_child_show_and_close_without_network(tmp_path):
    # Load a private test harness in this child only. Drive the actual CLI,
    # Tk event queue and parent pipe. No existing desktop process is selected.
    support = tmp_path / 'support'
    support.mkdir()
    (support / 'sitecustomize.py').write_text('''\
import os, sys
from pathlib import Path
folder = Path(os.environ["SCRIPTNEKO_DATA_DIR"])
def deny_network(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.bind"):
        (folder / "network-attempt").touch()
        raise AssertionError("Unexpected network attempt")
sys.addaudithook(deny_network)
import tkinter as tk
from scriptneko.desktop import windows
from scriptneko.desktop.renderer import NativeOverlay
windows._window_with_title = lambda *a, **k: None
windows._acquire_single_instance = lambda *a, **k: True
attributes = tk.Tk.attributes
def invisible(widget, *args):
    if len(args) == 2 and args[0] == "-alpha":
        args = ("-alpha", 0)
    return attributes(widget, *args)
tk.Tk.attributes = tk.Toplevel.attributes = invisible
tk.Tk.focus_force = lambda *args: None
run, reopen = NativeOverlay.run, NativeOverlay.reopen
def verify(view):
    assert view.luna and view.language == "pl" and view.transport is None
    assert view.settings_visible and view.controller.receiver is None
    assert view.controller.recording is None and not view.controller.closed
    assert view.root.winfo_exists() and not view.hidden
def ready(view):
    verify(view)
    (folder / "ready").touch()
    run(view)
    assert view.controller.closed
    (folder / "closed").touch()
def show(view):
    reopen(view)
    verify(view)
    (folder / "shown").touch()
NativeOverlay.run, NativeOverlay.reopen = ready, show
(folder / "installed").touch()
''', encoding='utf-8')
    from scriptneko.adapters.local_game_native import child_environment
    env = child_environment()
    env.update(SCRIPTNEKO_NATIVE_WARM_PIPE='1', SCRIPTNEKO_DATA_DIR=str(tmp_path), LOCALAPPDATA=str(tmp_path),
               PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
               PYTHONPATH=os.pathsep.join(map(str, (support, ROOT / 'src', ROOT))))
    process = subprocess.Popen(
        [sys.executable, str(ROOT / 'native_overlay.py'), '--luna', '--language', 'pl'],
        cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, creationflags=subprocess.CREATE_NO_WINDOW,
    )

    def wait(marker):
        deadline = time.monotonic() + 20
        while not (tmp_path / marker).exists():
            if process.poll() is not None:
                pytest.fail(f'Luna overlay exited before {marker}: {process.stderr.read()!r}')
            if time.monotonic() >= deadline:
                pytest.fail(f'Timed out waiting for {marker}')
            time.sleep(0.03)

    try:
        wait('installed')
        wait('ready')
        process.stdin.write(b'SHOW\n')
        process.stdin.flush()
        wait('shown')
        process.stdin.write(b'CLOSE\n')
        process.stdin.flush()
        # Do not close stdin until the child exits. EOF would also issue CLOSE.
        process.wait(timeout=10)
        output, error = process.communicate(timeout=3)
        assert process.returncode == 0 and not output and not error, (output, error)
        assert (tmp_path / 'closed').exists()
        assert not (tmp_path / 'network-attempt').exists()
        assert not list(tmp_path.rglob('*.ocr.json'))
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
