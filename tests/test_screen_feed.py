# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from unittest.mock import Mock, MagicMock

import pytest

from scriptneko.desktop import screen_feed as feed


def test_protocol_rejects_bad_dialogue_control_records_and_large_frames():
    assert feed._bounds(b'B-1680,0,180,60\n') == (-1680, 0, 180, 60)
    for box in (b'B0,0,12,16\n', b'B-1,2,-4,30\n', b'B0,1,10000,10000\n',
                b'B0,1,0031,14\n', b'B0,1,31,14', b'T0,1,31,14\n'):
        with pytest.raises(ValueError):
            feed._bounds(box)
    assert feed._frame(b'TP\n') == ('text', 'P')
    assert feed._frame(b'A\n') == ('active', True)
    for frame in (b'P', b'B0,1,31,14\n', b'T\n', b'Tx\x00\n', b'Ta\nb\n', b'Ta', b'T'+b'x'*16385+b'\n'):
        with pytest.raises(ValueError):
            feed._frame(frame)


def test_caption_and_session_frames_are_bounded():
    style = (22, 80, 34, 90, '明朝 UI')
    assert feed._frame('S22\t80\t34\t90\t明朝 UI\n'.encode()) == ('style', style)
    assert feed._style_bytes(style) == bytes([22, 80, 34, 90, 9]) + '明朝 UI'.encode()
    token = b'0' * 64
    assert feed._frame(b'G'+token+b'\t-\n') == ('game', (token, None))
    assert feed._frame(b'G'+token+b'\t'+token+b'\n') == ('game', (token, token))
    assert feed._frame(b'K'+token+b'\n') == ('saved', token)
    for raw in (b'Gwindow\t-\n', b'Kname\n', b'S1\t2\t3\t4\t@\n', b'S10\t99\t34\t99\t',
                b'S10\t99\t34\t99\t@Face\n', b'S10\t99\t34\t99\tFace\x00\n',
                b'S10\t99\t34\t99\t'+b'x'*65+b'\n', b'S10\t99\t34\t99\tF\tx\n'):
        with pytest.raises(ValueError):
            feed._frame(raw)


def test_overlay_avoids_box_on_secondary_display():
    screens = [(-1920, 0, 0, 1080), (0, 0, 1920, 1080)]
    assert feed.unobstructed((-1300, 800, 640, 200), (-1300, 750, 850, 300), screens) == (-1300, 538)
    assert feed.unobstructed((350, 20, 480, 200), (0, 20, 1800, 180), screens) == (350, 212)
    assert feed.unobstructed((10, 20, 800, 250), (200, 990, 950, 80), screens) is None


def test_pipe_uses_verified_helper_and_reports_only_full_stable_lines(monkeypatch):
    process = MagicMock()
    process.__enter__.return_value = process
    process.stdout = BytesIO(b'B10,20,900,80\nA\nTOne\nP\nA\nTTwo\nTunfinished')
    process.stdin = BytesIO()
    process.poll.return_value = None
    launch = Mock(return_value=process)
    monkeypatch.setattr(feed, '_launch', launch)
    live = feed.ScreenFeed(('tesseract', 'jpn'))
    live.acknowledge()
    live._run()
    assert process.stdin.getvalue() == b'\x01'
    assert list(live.events.queue) == [('area', (10, 20, 900, 80)), ('active', True),
                                       ('text', 'One'), ('active', False), ('active', True),
                                       ('text', 'Two'), ('end', 5)]
    launch.assert_called_once_with(('tesseract', 'jpn'), continuous=True, mode=0)
    process.kill.assert_called_once()
    process.wait.assert_called_once()


def test_cancel_before_selection_does_not_open_any_window(monkeypatch):
    launch = Mock(side_effect=AssertionError())
    monkeypatch.setattr(feed, '_launch', launch)
    live = feed.ScreenFeed(('windows', 'en-US'))
    live.close()
    live._run()
    launch.assert_not_called()
    assert live.events.empty()


def test_layout_protocol_rejects_bad_boxes_and_cross_engine_options():
    first, second = (0, 60, 200, 80), (0, 180, 200, 80)
    assert feed._frame(b'L0,60,200,80;0,60,200,80;0,180,200,80\n') == ('layout', (first, (first, second)))
    assert feed._frame(b'Rtesseract\tjpn_vert\t5\n') == ('reader', (('tesseract', 'jpn_vert'), 5))
    for data in (b'Rwindows\ten-US\t5\n', b'Rwindows\t../\t0\n', b'Rwindows\ten-US\t7\n',
                 b'L0,60,200,80;0,180,200,80\n', b'L0,60,200,80;0,60,200,80;0,60,200,80\n'):
        with pytest.raises(ValueError):
            feed._frame(data)
    assert feed.unobstructed((0, 80, 200, 70), first, [(0, 0, 600, 400)], (second,)) == (212, 80)
    live = feed.ScreenFeed(('windows', 'en-US'))
    live._process = Mock(stdin=BytesIO())
    assert not live.configure('save')
    live.areas = (first, second)
    for action in ('add', 'next', 'save'):
        assert live.configure(action) and not live.configure(action)
        live.configuring = False
    assert live._process.stdin.getvalue() == bytes((2, 3, 4))


def test_similar_never_merges_or_guesses(tmp_path):
    from scriptneko.desktop.luna_recording import LunaRecording
    from scriptneko.desktop.screen_review import review_candidate, similar
    rec = LunaRecording(tmp_path / 'test.ocr.json')
    original = '今日は学校から駅まで歩く。'
    reading = '今日は学校から択まで歩く。'
    rec.save(rec.capture(original), 'Walk')
    row = rec.capture(reading)
    assert review_candidate(rec, row) == 0 and not rec.translation(row)
    rec.capture(reading.replace('日', '曰'))
    assert review_candidate(rec, row) is None and not rec.translation(row)
    assert not similar('人', '入')
    for changed in ('Turn right at 4', 'Turn left at 5', 'Turn left at 4?', 'turn left at 4'):
        assert not similar('Turn left at 4', changed)
