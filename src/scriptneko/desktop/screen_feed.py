# SPDX-License-Identifier: GPL-3.0-only
"""A local, bounded OCR feed for the same editor and history as Luna."""
from queue import Full, Queue
import re
import subprocess
from threading import Event, Lock, Thread, Timer

from scriptneko.services.ocr_patch import MAX_TEXT_BYTES
from .luna_ocr import _choice, _launch, _reader


def _bounds(frame):
    if not frame.startswith(b'B') or not frame.endswith(b'\n') or len(frame) > 64:
        raise ValueError('Missing OCR selection')
    x, y, w, h = map(int, frame[1:-1].split(b','))
    if (frame != f'B{x},{y},{w},{h}\n'.encode() or max(abs(x), abs(y)) > 1_000_000 or
            not (30 <= w <= 10000 and 12 <= h <= 10000 and w * h <= 9_000_000)):
        raise ValueError('Invalid OCR selection')
    return x, y, w, h


def _style_bytes(style):
    points, opacity, background, ink, family = style
    if not (10 <= points <= 32 and 30 <= opacity <= 100 and 0 <= background <= 100 and
            20 <= ink <= 100 and family.strip() and not family.startswith('@') and
            len(family.encode('utf-16-le')) <= 128 and not re.search(r'[\x00-\x1f\x7f-\x9f]', family)):
        raise ValueError('Invalid caption settings')
    name = family.encode('utf-8')
    return bytes((points, opacity, background, ink, len(name))) + name


def _frame(raw):
    if raw in (b'A\n', b'P\n'):
        return 'active', raw == b'A\n'
    if raw.startswith(b'T') and raw.endswith(b'\n'):
        return 'text', _choice(raw[1:-1])
    if raw in (b'D\n', b'X\n'):
        return 'configured' if raw == b'D\n' else 'invalid', None
    if match := re.fullmatch(rb'G([0-9a-f]{64})\t(-|[0-9a-f]{64})\n', raw):
        window, layout = match.groups()
        return 'game', (window, None if layout == b'-' else layout)
    if re.fullmatch(rb'K[0-9a-f]{64}\n', raw):
        return 'saved', raw[1:-1]
    if raw.startswith(b'S') and raw.endswith(b'\n') and len(raw) <= 210:
        *fields, family = raw[1:-1].decode('utf-8').split('\t')
        if len(fields) != 4 or any(not re.fullmatch('[0-9]{1,3}', n) for n in fields):
            raise ValueError('Invalid caption fields')
        style = (*map(int, fields), family)
        _style_bytes(style)
        return 'style', style
    if raw.startswith(b'R') and raw.endswith(b'\n') and len(raw) < 100:
        engine, code, mode = raw[1:-1].decode('ascii').split('\t')
        if mode not in tuple('012345') or (mode != '0' and (engine != 'tesseract' or code not in ('jpn', 'jpn_vert'))):
            raise ValueError('Unsupported OCR filter')
        return 'reader', (_reader(engine, code), int(mode))
    if raw.startswith(b'L') and raw.endswith(b'\n') and len(raw) <= 576:
        current, *areas = [_bounds(b'B'+box+b'\n') for box in raw[1:-1].split(b';')]
        if 1 <= len(areas) <= 8 and current in areas and len(set(areas)) == len(areas):
            return 'layout', (current, tuple(areas))
    raise ValueError('Bad OCR frame')


def unobstructed(rect, box, areas, others=()):
    """Keep the editor on its current monitor and outside the selected text."""
    left, top, width, height = rect
    boxes = tuple(dict.fromkeys((box, *others)))

    def clear(px, py):
        return all(px+width <= x-8 or py+height <= y-8 or px >= x+w+8 or py >= y+h+8
                   for x, y, w, h in boxes)

    if clear(left, top):
        return None
    for a, b, c, d in areas:
        if not (a <= left+width//2 < c and b <= top+height//2 < d):
            continue
        tx = max(a, min(c-width, left))
        ty = max(b, min(d-height, top))
        candidates = []
        for x, y, w, h in boxes:
            candidates.extend(((tx, y-height-12), (tx, y+h+12), (x-width-12, ty), (x+w+12, ty)))
        candidates.extend((px, py) for px in (a, c-width) for py in (b, d-height))
        for px, py in candidates:
            if a <= px <= c-width and b <= py <= d-height and clear(px, py):
                return px, py
    return None


class ScreenFeed:
    """One reader. Tk drains events and acknowledges the on-screen selection."""

    def __init__(self, reader, mode=0, *, saved=False):
        self.reader = _reader(*reader)
        self.mode = mode
        self.saved = saved
        self.configuring = False
        self.invalid = False
        self.areas = ()
        self.current = None
        self.events = Queue(maxsize=32)
        self.selected = Event()
        self.revealing = False
        self.binding = False
        self.stopped = Event()
        self._lock = Lock()
        self._process = None
        self._timeout = False

    def start(self):
        Thread(target=self._run, name='Screen OCR', daemon=False).start()

    def _emit(self, *event):
        while not self.stopped.is_set():
            try:
                self.events.put(event, timeout=.05)
                return True
            except Full:
                continue
        return False

    def acknowledge(self):
        self.selected.set()

    def configure(self, action, style=None):
        token = {'add': b'\x02', 'next': b'\x03', 'save': b'\x04'}[action]
        if action == 'save' and style is not None:
            token = b'\x05' + _style_bytes(style)
        with self._lock:
            if self.configuring or self.stopped.is_set() or self._process is None or not self.areas:
                return False
            try:
                self._process.stdin.write(token)
                self._process.stdin.flush()
            except (OSError, ValueError):
                return False
            self.configuring = True
            self.invalid = False
            return True

    def _expire(self):
        with self._lock:
            if not self.selected.is_set() and self._process is not None:
                self._timeout = True
                self._process.kill()

    def close(self):
        self.stopped.set()
        self.selected.set()
        # Interrupt either a modal picker or a blocked pipe read without
        # waiting in Tk. Only the worker reaps this exact child process.
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                self._process.kill()

    def _read(self, process):
        raw = process.stdout.readline(65)
        if not raw:
            return process.wait(timeout=2) or 5
        rect = _bounds(raw)
        if not self._emit('area', rect) or not self.selected.wait(10) or self.stopped.is_set():
            return 2
        process.stdin.write(b'\x01')
        process.stdin.flush()
        while not self.stopped.is_set():
            raw = process.stdout.readline(MAX_TEXT_BYTES+3)
            if not raw:
                return process.wait(timeout=2) or 5
            if not self._emit(*_frame(raw)):
                break
        return 2

    def _run(self):
        code = 5
        try:
            if self.stopped.is_set():
                return
            options = {'saved': True} if self.saved else {}
            with _launch(self.reader, continuous=True, mode=self.mode, **options) as process:
                watchdog = Timer(90, self._expire)
                watchdog.daemon = True
                try:
                    with self._lock:
                        self._process = process
                        if self.stopped.is_set():
                            return
                    watchdog.start()
                    code = self._read(process)
                finally:
                    watchdog.cancel()
                    with self._lock:
                        self._process = None
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=3)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            code = 5
        finally:
            self._emit('end', 6 if self._timeout else code)
