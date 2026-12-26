# SPDX-License-Identifier: GPL-3.0-only
"""Explicit single and continuous local OCR for the native recording overlay."""

from hashlib import sha256
import re
import subprocess
from threading import Event, Thread
from time import monotonic

from scriptneko.adapters.local_game_native import child_environment
from scriptneko.adapters.ocr_player_pins import EXECUTABLE_SHA256
from scriptneko.game_library.paths import open_readonly
from scriptneko.resources import application_root
from scriptneko.services import ocr_patch

_PLAYER = 'static/runtime/ocr-player/ScriptNekoOCR.exe'
_MAX_EXE = 16 * 1024**2
_MAX_LIST = 32 * 1024
_CODE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')


def _reader(engine, code):
    if engine not in ('windows', 'tesseract') or not _CODE.fullmatch(code):
        raise ValueError('Invalid OCR language')
    return engine, code


def readers(data):
    if len(data) > _MAX_LIST:
        raise ValueError('Invalid OCR list length')
    if not data:
        return ()
    entries = {}
    for row in data.decode('ascii').removesuffix('\n').split('\n'):
        engine, _, code = row.partition('\t')
        entries[_reader(engine, code)] = None
    return tuple(entries)


def _choice(data):
    if not 0 < len(data) <= ocr_patch.MAX_TEXT_BYTES or data.startswith(b'\xef\xbb\xbf'):
        raise ValueError('Invalid OCR result')
    text = data.decode('utf-8')
    ocr_patch._validated(text)
    if not text or ocr_patch._SPACE.sub(' ', text).strip(' ') != text:
        raise ValueError('Expected one normalized OCR result')
    return text


def _launch(reader, *, continuous=False, mode=0, add_model=False, saved=False):
    command = '--stream-ocr' if continuous else '--read-choice'
    if saved:
        if not continuous or not reader or add_model:
            raise ValueError('Expected live screen reader')
        command = '--stream-saved'
    args = ['--list-readers'] if reader is None else [command, *_reader(*reader)]
    if type(mode) is not int or mode not in range(6):
        raise ValueError('Invalid OCR mode')
    if add_model:
        if reader is not None or continuous or mode:
            raise ValueError('Unexpected language dialog arguments')
        args = ['--add-model']
    if mode:
        if reader not in (('tesseract', 'jpn'), ('tesseract', 'jpn_vert')):
            raise ValueError('Expected Japanese Tesseract model')
        args.append(str(mode))
    root = application_root()
    path = root / _PLAYER
    # Keep the verified file and its parents pinned until CreateProcess returns.
    with open_readonly(root, _PLAYER, prevent_changes=True, writable_parents=True) as src:
        body = src.read(_MAX_EXE + 1)
        if len(body) > _MAX_EXE or sha256(body).hexdigest() != EXECUTABLE_SHA256:
            raise OSError('Unverified OCR player')
        return subprocess.Popen(
            [str(path), *args], cwd=path.parent, env=child_environment(), shell=False,
            stdin=subprocess.PIPE if continuous else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            close_fds=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


class OcrJob:
    """One bounded player invocation. Never send text, file paths or credentials on argv."""

    def __init__(self, reader, dispatch, callback, *, add_model=False):
        self.reader = reader
        self.mode = 0
        self.add_model = add_model
        self._dispatch = dispatch
        self._callback = callback
        self._cancel = Event()

    def start(self):
        Thread(target=self._run, name='Luna OCR', daemon=False).start()

    def cancel(self):
        self._cancel.set()

    def _invoke(self):
        deadline = monotonic() + (600 if self.add_model else 10 if self.reader is None else 90)
        if self._cancel.is_set():
            return 2, None
        with _launch(self.reader, mode=self.mode, add_model=self.add_model) as process:
            try:
                # The pinned helper writes at most 32 KiB of language codes or
                # 16 KiB of text. Drain its pipe while the selector is running.
                while not self._cancel.is_set():
                    if monotonic() >= deadline:
                        return 6, None
                    try:
                        data, _ = process.communicate(timeout=.1)
                    except subprocess.TimeoutExpired:
                        continue
                    if process.returncode:
                        return process.returncode, None
                    if self.add_model:
                        if not data:
                            return 0, None  # The user selected Refresh after a Windows change.
                        if not re.fullmatch(rb'tesseract\t[a-z][a-z_]{1,39}\n', data):
                            raise ValueError('Invalid model selection')
                        return 0, readers(data)[0]
                    return 0, readers(data) if self.reader is None else _choice(data)
                return 2, None
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()

    def _run(self):
        try:
            code, result = self._invoke()
        except Exception:
            # Always restore the overlay on a failed child invocation. Never
            # send exception text (possibly containing dialogue) to the UI.
            code, result = 5, None
        if not self._cancel.is_set():
            self._dispatch(lambda: self._callback(self, code, result))
