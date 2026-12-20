# SPDX-License-Identifier: GPL-3.0-only
"""Verify LUNARiA's auxiliary VP9 image panels with a local pinned decoder."""

from os import environ
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


DECODER_ENV = 'SCRIPTNEKO_LUNARIA_TRUSTED_FFMPEG'
DECODER_SHA256 = '1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'
MAX_WEBM = 64 * 1024**2
MAX_TRACE = 1024**2
FRAME = re.compile(rb'0,\s*(-?\d+),\s*(-?\d+),\s*(\d+),\s*(\d+),\s*([a-f0-9]{64})')


def require(condition, message, code='invalid'):
    if not condition:
        raise GameAssetError(code, message)


def capture(tool, source, trace, rectangle, checkpoint):
    x, y, width, height = rectangle
    args = [str(tool), '-v', 'error', '-nostdin', '-xerror', '-err_detect', 'explode',
            '-protocol_whitelist', 'file', '-threads', '1', '-noautorotate', '-f', 'webm',
            '-i', str(source), '-map', '0:v:0', '-an', '-sn', '-dn',
            '-vf', f'crop={width}:{height}:{x}:{y}:exact=1', '-fps_mode', 'passthrough',
            '-enc_time_base:v', '1/1000', '-pix_fmt', 'yuv420p', '-c:v', 'rawvideo',
            '-threads:v', '1', '-f', 'framehash', '-hash', 'sha256', '-']
    environment = {key: value for key, value in environ.items() if key.upper() != 'FFREPORT'}
    with trace.open('w+b') as sink:
        try:
            process = subprocess.Popen(args, env=environment, cwd=tool.parent, stdin=subprocess.DEVNULL,
                                       stdout=sink, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError as error:
            raise GameAssetError('decoder_unavailable', 'Cannot launch the LUNARiA panel decoder') from error
        with process:
            deadline = monotonic() + 180
            try:
                while True:
                    checkpoint()
                    require(monotonic() < deadline and trace.stat().st_size <= MAX_TRACE,
                            'LUNARiA panel decoder exceeded its local work limit', 'decoder_timeout')
                    try:
                        process.wait(timeout=.25)
                        break
                    except subprocess.TimeoutExpired:
                        continue
                require(process.returncode == 0 and trace.stat().st_size <= MAX_TRACE,
                        'LUNARiA panel failed strict local decoding')
            finally:
                if process.poll() is None:
                    process.kill()
        sink.seek(0)
        return sink.read(MAX_TRACE + 1).splitlines()


def panel_facts(tool, archive, room, rectangle, expected_frames, checkpoint):
    require(0 < len(archive) <= MAX_WEBM, 'LUNARiA panel stream exceeds its byte limit', 'limit')
    source, trace = room / 'candidate.webm', room / 'panel.sha256'
    with source.open('xb') as stream:
        stream.write(archive)
    lines = capture(tool, source, trace, rectangle, checkpoint)
    source.unlink()
    trace.unlink()
    _, _, width, height = rectangle
    headers = {b'#tb 0: 1/1000', f'#dimensions 0: {width}x{height}'.encode('ascii')}
    require(headers.issubset(lines), 'LUNARiA panel dimensions or time base differ')
    rows = [FRAME.fullmatch(line) for line in lines if not line.startswith(b'#')]
    require(len(rows) == expected_frames
            and all(row and int(row[4]) == width * height * 3 // 2 for row in rows),
            'LUNARiA panel did not decode all expected frames')
    return tuple(row.groups() for row in rows)


def compare_auxiliary(original, candidate, rectangle, expected_frames, checkpoint, *, parent):
    tool = Path(environ.get(DECODER_ENV, ''))
    require(tool.is_absolute() and tool.name.casefold() == 'ffmpeg.exe',
            'Configure the pinned local LUNARiA panel decoder', 'decoder_unavailable')
    try:
        with open_readonly(tool.parent, tool.name, prevent_changes=True) as pinned:
            require(hash_stream(pinned, 128 * 1024**2, checkpoint)['sha256'] == DECODER_SHA256,
                    'LUNARiA panel decoder differs from the approved SHA-256', 'decoder_unavailable')
            with TemporaryDirectory(prefix='lunaria-panel-', dir=parent) as path:
                room = Path(path)
                stock = panel_facts(tool, original, room, rectangle, expected_frames, checkpoint)
                edited = panel_facts(tool, candidate, room, rectangle, expected_frames, checkpoint)
                return stock == edited
    except OSError as error:
        raise GameAssetError('decoder_unavailable', 'Cannot lease the local LUNARiA panel verifier') from error
