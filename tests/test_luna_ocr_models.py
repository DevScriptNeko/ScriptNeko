# SPDX-License-Identifier: GPL-3.0-only
"""Use real, withdrawn Tk controls and a fake native language dialog."""

import sys
from types import SimpleNamespace

import pytest


@pytest.mark.skipif(sys.platform != 'win32', reason='Native Windows/Tk overlay')
def test_add_language_refreshes_reader_list_without_recording(monkeypatch):
    import tkinter as tk

    from scriptneko.desktop.controls import RoundedButton
    from scriptneko.desktop.luna_controller import LunaController
    from scriptneko.desktop.luna_ocr import OcrJob
    from scriptneko.desktop.luna_ocr_panel import OcrPanel

    calls = []
    monkeypatch.setattr(OcrJob, 'start', lambda job: calls.append(job))
    root = tk.Tk()
    root.withdraw()
    try:
        theme = dict.fromkeys(('card', 'speaker', 'button', 'text', 'confirm-active', 'button-active',
                               'settings', 'border'), '#212032')
        theme['ui-font-family'] = 'Segoe UI'
        view = SimpleNamespace(settings_content=root, theme=theme, tr=lambda key: key,
                               _widget=lambda widget, *args, **kw: widget(*args, **kw),
                               _theme_configure=lambda widget, **kw: widget.configure(**kw),
                               _button=lambda body, text, cmd: RoundedButton(body, text=text, command=cmd),
                               ui_scale=3.)
        ctrl = view.controller = LunaController(view, root)
        panel = OcrPanel(view, None)
        view.luna_panel = SimpleNamespace(ocr=panel)
        panel.ready()
        panel._layout(SimpleNamespace(width=250))
        assert panel.add.cget('text') == 'native.lunaOcrAddLanguage'
        assert panel.add.cget('state') == 'normal' and panel.read.cget('state') == 'disabled'
        assert not calls
        panel.add.invoke()
        dialog = calls.pop()
        assert dialog.add_model and dialog.reader is None and panel.add.cget('state') == 'disabled'
        panel.add.invoke()
        panel.refresh.invoke()
        assert not calls
        selected = ('tesseract', 'chi_tra_vert')
        dialog._callback(dialog, 0, selected)
        refresh = calls.pop()
        assert refresh.reader is None and not refresh.add_model
        refresh._callback(refresh, 0, (('windows', 'ja'), selected))
        assert panel.selected == selected and panel.languages.current() == 1
        assert ctrl.recording is None and ctrl.ocr_job is None and not calls
        panel.add.invoke()
        cancelled = calls.pop()
        cancelled._callback(cancelled, 2, None)
        assert not calls and panel.selected == selected
        panel.add.invoke()
        stale = calls.pop()
        ctrl._cancel_ocr()
        stale._callback(stale, 0, ('tesseract', 'jpn'))
        assert panel.selected == selected and not calls
        ctrl.screen = SimpleNamespace(areas=())
        panel.ready()
        panel.add.invoke()
        assert not calls and panel.add.cget('state') == 'disabled'
    finally:
        root.destroy()
