# SPDX-License-Identifier: GPL-3.0-only
"""Build a self-contained player ZIP exclusively from verified app resources."""

from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED

from scriptneko.game_library.paths import open_readonly
from scriptneko.resources import application_root
from scriptneko.services.edits import EditError

_RUNTIME = "static/runtime/ocr-player/"
_GPL_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
_MODELS = ("jpn.traineddata", "jpn_vert.traineddata", "LICENSE", "NOTICE")
_README = b"""ScriptNeko OCR Player for Windows 10/11 (.NET Framework 4.8)

1. Extract the whole ZIP to its own folder outside the game.
2. Run ScriptNekoOCR.exe. It opens Player when translation.snocr is beside it.
3. Check Game language. To select a specific reader, use More options.
   Windows OCR uses the installed Windows recognition language.
   Tesseract 5 is optional and must be installed separately in Program
   Files. The tessdata folder includes both Japanese reading directions.
4. Open the game in windowed or borderless mode. Click Select dialogue
   and drag around the dialogue. Playback starts automatically. Keep
   notifications and private windows clear. Hover over a subtitle to
   see the original. Use More options for Saved areas and other settings.
5. To write your own lines, choose Translate it myself before you start.
   The original patch stays unchanged. Click Pause to stop capturing.
   Ctrl + Alt + F8 can also toggle playback when available.
6. For a menu choice, press Ctrl + Alt + F6 and drag around just that
   option. Your original dialogue area stays selected. For slow text,
   select Hotkey only before Start and press Ctrl + Alt + F7 each time
   a full line appears. A manual subtitle lasts five seconds.
7. Pause and open More options, then View & history. Adjust the style, turn
   on the original text, or check recent missed lines. Apply for session
   is temporary. Save on this PC stores only subtitle settings.
   The last 64 results stay in memory until a patch is opened or you exit.
8. For a recurring menu, press Ctrl + Alt + F5 in the game and select
   a second area. Use Ctrl + Alt + F10 to switch back. Only the active
   area is read. Keep up to eight areas until you close OCR, reselect
   the main area or move or resize the window.

The player matches recognized text to the translations in translation.snocr
and shows matches in an overlay. It leaves the game files untouched.
If nothing appears, wait for the full text and check the OCR language,
region and resolution. Pause and click Check last OCR to see the last
complete read. A small recognition difference can prevent a match.
The lookup key count includes spelling with and without CJK spacing.
Moving or resizing the game stops capture. Use Saved areas, Preview in
game and click inside the game window. If the aspect ratio changed, press
Space to switch between black bars and full window. Drag to correct the
outline. Press Enter to accept or Esc to cancel, then Start when ready.

ScriptNekoOCR.exe is licensed under GNU GPL version 3 only. See LICENSE.
The corresponding source and build instructions are in ScriptNekoOCR-source.zip.
For the Japanese models see tessdata/LICENSE and tessdata/NOTICE.
The translation and the game have their own rights holders.
"""


def _resources():
    from .ocr_player_pins import EXECUTABLE_SHA256, SOURCE_SHA256, TESSDATA_SHA256

    return {
        "LICENSE": _GPL_SHA256,
        "ScriptNekoOCR.exe": EXECUTABLE_SHA256,
        "ScriptNekoOCR-source.zip": SOURCE_SHA256,
        **{"tessdata/" + name: TESSDATA_SHA256[name] for name in _MODELS},
    }


def write_patch(spool, table, max_files, max_file_bytes, max_bytes):
    """Pin reads to application resources. Hash the bytes actually delivered."""
    try:
        resources = _resources()
    except (ImportError, KeyError) as exc:
        raise EditError("unavailable", "OCR player verification data unavailable") from exc
    if len(resources) + 2 > max_files:
        raise EditError("too_large", "Too many OCR player files")
    total = 0
    root = application_root()
    with ZipFile(spool, "w", ZIP_DEFLATED) as archive:
        def add(name, raw):
            nonlocal total
            total += len(raw)
            if len(raw) > max_file_bytes or total > max_bytes:
                raise EditError("too_large", "OCR patch exceeds export size limits")
            archive.writestr(name, raw)

        add("translation.snocr", table)
        add("README.txt", _README)
        for name, expected in resources.items():
            path = name if name == "LICENSE" else _RUNTIME + name
            try:
                with open_readonly(root, path, prevent_changes=True, writable_parents=True) as src:
                    raw = src.read(16 * 1024**2 + 1)
            except (OSError, ValueError) as exc:
                raise EditError("unavailable", "OCR player files are unavailable") from exc
            if len(raw) > 16 * 1024**2 or sha256(raw).hexdigest() != expected:
                raise EditError("unavailable", "OCR player file verification failed")
            add(name, raw)
