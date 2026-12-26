# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the pipe protocol without launching a picker or reading a screen."""

from hashlib import sha256
import subprocess
from unittest.mock import MagicMock, Mock

import pytest

from scriptneko.desktop import luna_ocr as ocr


def test_readers_accept_only_engine_and_source_language():
    assert ocr.readers(b'') == ()
    assert ocr.readers(b'windows\ten-US\ntesseract\tjpn_vert\nwindows\ten-US\n') == (
        ('windows', 'en-US'), ('tesseract', 'jpn_vert'))
    for data in (b'windows\t', b'--bad\tpl', b'windows\t--help', b'windows\ta\n\n', b'tesseract\ta\x00',
                 b'windows\tja\tJP', b'windows\t../x', b'windows\tja\r\n', b'windows\t\xff',
                 b'tesseract\t'+b'j'*65, b'windows\tpl\n'*4000):
        with pytest.raises(ValueError):
            ocr.readers(data)


def test_one_normalized_utf8_result_only():
    assert ocr._choice('行く？'.encode()) == '行く？'
    assert len(ocr._choice(b'a'*16384)) == 16384
    for data in (b'', b' ', b'\xff', b'abc\x00', b'abc\n', b'ABC\r\nDEF', b'\xef\xbb\xbfX',
                 b'a'*16385, '　'.encode(), b'\x01'):
        with pytest.raises(ValueError):
            ocr._choice(data)


def test_pinned_local_binary_with_private_stdio_and_environment(tmp_path, monkeypatch):
    binary = tmp_path / ocr._PLAYER
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b'fake')
    popen = Mock()
    monkeypatch.setattr(ocr.subprocess, 'Popen', popen)
    monkeypatch.setattr(ocr, 'application_root', lambda: tmp_path)
    monkeypatch.setenv('SCRIPTNEKO_API_KEY', 'do-not-share')
    with pytest.raises(OSError):
        ocr._launch(None)
    with pytest.raises(OSError):
        ocr._launch(None, add_model=True)
    popen.assert_not_called()
    monkeypatch.setattr(ocr, 'EXECUTABLE_SHA256', sha256(b'fake').hexdigest())
    with pytest.raises(ValueError):
        ocr._launch(('tesseract', '../../unexpected'))
    popen.assert_not_called()
    ocr._launch(None)
    assert popen.call_args.args == ([str(binary), '--list-readers'],)
    ocr._launch(None, add_model=True)
    assert popen.call_args.args == ([str(binary), '--add-model'],)
    assert popen.call_args.kwargs['stdin'] == subprocess.DEVNULL
    assert popen.call_args.kwargs['stdout'] == subprocess.PIPE
    assert 'SCRIPTNEKO_API_KEY' not in popen.call_args.kwargs['env']
    for reader, flags in [(('tesseract', 'jpn'), {}), (None, {'mode': 1}), (None, {'continuous': True})]:
        with pytest.raises(ValueError):
            ocr._launch(reader, add_model=True, **flags)
    ocr._launch(('windows', 'ja-JP'))
    assert popen.call_args.args == ([str(binary), '--read-choice', 'windows', 'ja-JP'],)
    options = popen.call_args.kwargs
    assert options['shell'] is False and options['cwd'] == binary.parent
    assert options['stdout'] == subprocess.PIPE
    assert options['stdin'] == options['stderr'] == subprocess.DEVNULL
    assert 'SCRIPTNEKO_API_KEY' not in options['env']
    ocr._launch(('tesseract', 'jpn_vert'), continuous=True, mode=3)
    assert popen.call_args.args == ([str(binary), '--stream-ocr', 'tesseract', 'jpn_vert', '3'],)
    assert popen.call_args.kwargs['stdin'] == subprocess.PIPE
    assert popen.call_args.kwargs['stdout'] == subprocess.PIPE
    popen.reset_mock()
    for engine, mode in [(('windows', 'en-US'), 3), (('tesseract', 'eng'), 2),
                         (('tesseract', 'jpn'), True), (('tesseract', 'jpn'), 6)]:
        with pytest.raises(ValueError):
            ocr._launch(engine, continuous=True, mode=mode)
    popen.assert_not_called()


@pytest.fixture
def player(monkeypatch):
    player = MagicMock()
    player.__enter__.return_value = player
    player.poll.return_value = player.returncode = 0
    monkeypatch.setattr(ocr, '_launch', Mock(return_value=player))
    return player


@pytest.mark.parametrize('code', [0, 2, 3, 4, 5])
def test_completion_runs_only_via_dispatch_and_ignores_text_on_failure(player, code):
    player.returncode = code
    player.communicate.return_value = ('選ぶ'.encode(), None)
    pending = []
    done = Mock()
    job = ocr.OcrJob(('tesseract', 'jpn'), pending.append, done)
    job._run()
    done.assert_not_called()
    pending.pop()()
    done.assert_called_once_with(job, code, None if code else '選ぶ')
    player.kill.assert_not_called()


def test_timeout_kills_and_reaps_picker(player, monkeypatch):
    player.poll.return_value = None
    monkeypatch.setattr(ocr, 'monotonic', Mock(side_effect=[0, 1, 91]))
    player.communicate.side_effect = [subprocess.TimeoutExpired('player', .1), (b'', None)]
    job = ocr.OcrJob(('windows', 'ja'), None, None)
    assert job._invoke() == (6, None)
    player.kill.assert_called_once()
    assert player.communicate.call_count == 2


def test_worker_failure_always_restores_overlay_without_leaking_ocr_text(player):
    player.communicate.return_value = (b'private text\xff', None)
    pending = []
    done = Mock()
    job = ocr.OcrJob(('tesseract', 'jpn'), pending.append, done)
    job._run()
    pending.pop()()
    done.assert_called_once_with(job, 5, None)


def test_cancel_before_or_during_selection(player):
    job = ocr.OcrJob(('windows', 'ja'), Mock(), Mock())
    job.cancel()
    job._run()
    ocr._launch.assert_not_called()
    job._dispatch.assert_not_called()
    job = ocr.OcrJob(('windows', 'ja'), Mock(), Mock())
    player.poll.return_value = None

    def wait(**kwargs):
        if kwargs:
            job.cancel()
            raise subprocess.TimeoutExpired('player', .1)
        return b'', None

    player.communicate.side_effect = wait
    job._run()
    player.kill.assert_called_once()
    assert player.communicate.call_count == 2
    job._dispatch.assert_not_called()


@pytest.mark.parametrize(('output', 'status', 'result'), [
    (b'', 0, None),
    (b'tesseract\tjpn_vert\n', 0, ('tesseract', 'jpn_vert')),
    (b'windows\tja\n', 5, None),
    (b'tesseract\t../../file\n', 5, None),
    (b'tesseract\teng\ntesseract\teng\n', 5, None),
    (b'tesseract\teng\nprivate', 5, None),
])
def test_model_picker_never_returns_ocr_text(player, output, status, result):
    player.communicate.return_value = (output, None)
    callback = Mock()
    job = ocr.OcrJob(None, lambda fn: fn(), callback, add_model=True)
    job._run()
    callback.assert_called_once_with(job, status, result)
    ocr._launch.assert_called_once_with(None, add_model=True, mode=0)
    player.kill.assert_not_called()
