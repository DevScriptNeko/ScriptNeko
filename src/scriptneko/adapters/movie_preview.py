# SPDX-License-Identifier: GPL-3.0-only
"""Optional local preview for verified Steam movies. Never launch game tools."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
from shutil import copyfileobj
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Lock
from weakref import finalize

DEMUX = {'.bk2': 'bink', '.mpg': 'mpeg', '.wmv': 'asf', '.ogv': 'ogg'}
MEMBER_DEMUX = {**DEMUX, '.ivf': 'ivf', '.mkv': 'matroska', '.usm': 'usm'}
LIMIT = 512 * 1024**2


class MovieSlice:
    """A read-only window in a file held open by the caller."""

    def __init__(self, stream, offset, size):
        self.stream, self.offset, self.size = stream, offset, size
        self.seek(0)

    def seek(self, pos):
        if not 0 <= pos <= self.size:
            raise ValueError('Outside movie')
        self.stream.seek(self.offset + pos)
        self.pos = pos
        return pos

    def read(self, n=-1):
        left = self.size - self.pos
        block = self.stream.read(left if n < 0 else min(n, left))
        self.pos += len(block)
        return block


def encoder():
    # Ignore relative PATH segments and never search the process working directory.
    explicit = os.environ.get('SCRIPTNEKO_FFMPEG')
    name = 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'
    paths = [Path(explicit)] if explicit else [
        Path(p) / name for p in os.get_exec_path() if p and Path(p).is_absolute()
    ]
    for path in paths:
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def convert(source, ext, target):
    if ext == '.ivf':
        from .dr1_ivf import convert as convert_ivf
        return convert_ivf(source, target)
    if isinstance(source, MovieSlice):
        # A decoder must never receive the archive handle or adjacent bytes.
        with TemporaryFile() as clip:
            source.seek(0)
            copyfileobj(source, clip, 1024**2)
            if clip.tell() != source.size:
                raise OSError('Incomplete movie')
            return convert(clip, ext, target)
    if ext == '.bk2':
        from .bink_movie_preview import convert_bink
        return convert_bink(source, target, LIMIT)
    filters = "scale=w='min(960,iw)':h=-2:flags=bilinear"
    if ext == '.usm':
        # The verified 912450 USM streams are CFR, one decoded frame per tick.
        # Avoid a one-frame gap in FFmpeg's generated MPEG-1 timestamps.
        filters += ',setpts=N'
    if ext == '.ogv':
        from .theora_tail import hold_frames
        hold = hold_frames(source)
        if hold:
            filters += f',tpad=stop_mode=clone:stop={hold}'
    exe = encoder()
    if not exe:
        raise OSError('Missing FFmpeg')
    args = [exe, '-nostdin', '-v', 'error', '-n', '-protocol_whitelist', 'pipe',
            '-threads', '2', '-f', MEMBER_DEMUX[ext], '-i', 'pipe:0', '-map', '0:v:0',
            '-map', '0:a:0?', '-map_metadata', '-1', '-map_chapters', '-1',
            '-vf', filters, '-pix_fmt', 'yuv420p',
            '-c:v', 'libx264', '-threads', '4', '-preset', 'ultrafast', '-crf', '22',
            '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart',
            '-fs', str(LIMIT), str(target)]
    source.seek(0, 2)  # discard buffered reads before passing the OS handle
    source.seek(0)
    try:
        subprocess.run(args, stdin=source, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=180, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.SubprocessError as exc:
        raise OSError('Preview conversion failed') from exc
    if not 0 < target.stat().st_size < LIMIT:
        raise OSError('Invalid preview size')


class _Folder:
    def __init__(self):
        folder = TemporaryDirectory(prefix='scriptneko-movie-')
        self.name = folder.name
        self.cleanup = finalize(self, folder.cleanup)


class PreviewCache:
    """One cached movie per server. Active range readers keep their directory alive."""
    def __init__(self):
        self.lock = Lock()
        self.latest = None

    @contextmanager
    def open(self, key, source, ext):
        with self.lock:
            if not self.latest or self.latest[0] != key:
                folder = _Folder()
                target = Path(folder.name) / 'preview.mp4'
                try:
                    convert(source, ext, target)
                except Exception:
                    folder.cleanup()
                    raise
                self.latest = key, folder, target
            _, folder, target = self.latest
            stream = target.open('rb')
        with stream:
            yield stream, os.fstat(stream.fileno()).st_size, 'video/mp4'
