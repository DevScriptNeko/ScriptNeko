"""Isolated real Windows overlay preview; no server or user preferences are used.

The default run maps the renderer invisibly and reports layout metrics. Pass
``--show`` explicitly for a temporary visible preview (it closes automatically).
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import sys
import tempfile
import time
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _rect(widget):
    return dict(x=widget.winfo_rootx(), y=widget.winfo_rooty(),
                width=widget.winfo_width(), height=widget.winfo_height(),
                mapped=bool(widget.winfo_ismapped()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--show', action='store_true', help='Show the isolated native window')
    parser.add_argument('--inspectable', action='store_true',
                        help='Give the fixture a standard window frame for native inspection tools')
    parser.add_argument('--opaque', action='store_true',
                        help='Use 100 percent window, text, and background opacity in this fixture')
    parser.add_argument('--settings', action='store_true', help='Open the settings view')
    parser.add_argument('--width', type=int, default=760)
    parser.add_argument('--height', type=int,
                        help='Defaults to 360 for the editor, 680 for settings')
    parser.add_argument('--geometry', help='Optional Tk geometry, e.g. 760x360+80+180')
    parser.add_argument('--fixed-size', action='store_true',
                        help='Disable optional text-driven height expansion in this preview')
    parser.add_argument('--seconds', type=float, default=2,
                        help='Preview lifetime, capped at 180 seconds')
    parser.add_argument('--output', type=Path, help='Write the JSON metrics to this file')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('This fixture requires Windows/Tk/GDI')
    height = args.height or (680 if args.settings else 360)
    geometry = args.geometry or f'{args.width}x{height}+80+100'
    match = re.fullmatch(r'(\d+)x(\d+)[+-]-?\d+[+-]-?\d+', geometry)
    if not match:
        parser.error('Preview geometry must use WIDTHxHEIGHT+X+Y')
    if not 300 <= int(match[1]) <= 1800 or not 150 <= int(match[2]) <= 1200:
        parser.error('Preview dimensions are outside the supported fixture range')

    import tkinter as tk
    import scriptneko.desktop.renderer as native

    identity = dict(server_id='isolated-native-preview', project_id='native-preview',
                    actor_id=1, project_name='Podgląd nakładki')
    transport = Mock(handshake=lambda: identity)
    # Every transport call is deliberately a test failure, not a local request.
    transport.request.side_effect = AssertionError('Preview cannot access a server')
    transport.save.side_effect = AssertionError('Preview cannot save to a server')
    overlay = None
    with tempfile.TemporaryDirectory(prefix='scriptneko-native-preview-') as temporary, ExitStack() as patches:
        patches.enter_context(patch.object(native.OverlayController, 'start'))
        patches.enter_context(patch.object(native.OverlayController, 'schedule_poll'))
        patches.enter_context(patch.object(native.OverlayController, 'save_now'))
        patches.enter_context(patch.object(native.NativeOverlay, '_refresh_dictionaries'))
        patches.enter_context(patch.object(tk.Misc, 'focus_force'))
        # Constructor helper windows remain withdrawn while preparing the view.
        if not args.show:
            patches.enter_context(patch.object(tk.Toplevel, 'deiconify'))
            patches.enter_context(patch.object(native.NativeOverlay, '_raise_layers'))
            patches.enter_context(patch.object(native.NativeOverlay, '_apply_layer_opacity'))
        try:
            overlay = native.NativeOverlay('http://127.0.0.1:1', 'b' * 32,
                transport=transport, identity=identity, preferences_root=Path(temporary), language='pl')
            overlay.collapse_header_var.set(False)
            if args.inspectable:
                overlay.root.overrideredirect(False)
                overlay.root.attributes('-toolwindow', False)
                overlay.root.title('ScriptNeko — native preview')
            if args.opaque:
                for variable in (overlay.window_opacity_var, overlay.text_opacity_var,
                                 overlay.background_opacity_var):
                    variable.set(100)
                overlay._apply_settings(save=False)
            if args.fixed_size:
                overlay.auto_expand_height_var.set(False)
            overlay.root.geometry(geometry)
            if not args.show:
                overlay.root.attributes('-alpha', 0)
                overlay.root.tk.call('wm', 'deiconify', overlay.root._w)
            # Native resize/layout is asynchronous. Let the requested viewport
            # settle before delivering the first synthetic dialogue state.
            overlay.root.update_idletasks()
            overlay.root.update()
            overlay.controller.apply_state(dict(success=True, index=12, total=41566,
                entry=dict(id=13, revision=0, project_id='native-preview', document_id='scene',
                           speaker='player', source_text="Hey, I’m back where I started!",
                           target_text='Hej, wróciłem do punktu wyjścia!', target_locale='pl')))
            if args.settings:
                overlay.toggle_settings()
            overlay._set_status(overlay.tr('native.saved'))
            deadline = time.monotonic() + min(180, max(.2, args.seconds))
            while time.monotonic() < deadline and not overlay.controller.closed:
                overlay.root.update()
                time.sleep(.01)
            if overlay.controller.closed:
                return 0
            metrics = dict(mode='settings' if args.settings else 'editor',
                           visible=args.show, inspectable=args.inspectable,
                           opaque=args.opaque, root=_rect(overlay.root),
                           source=_rect(overlay.source_container),
                           translation=_rect(overlay.translation_container),
                           header=_rect(overlay.header_window),
                           settings=_rect(overlay.settings_frame),
                           settings_content=_rect(overlay.settings_content),
                           network_calls=transport.request.call_count + transport.save.call_count,
                           production_preferences_used=False)
            output = json.dumps(metrics, ensure_ascii=False, indent=2)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(output + '\n', encoding='utf-8')
            print(output)
            return 0
        finally:
            if overlay is not None and not overlay.controller.closed:
                overlay.close()


if __name__ == '__main__':
    raise SystemExit(main())
