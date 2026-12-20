"""Invisible, isolated real Tk overlay drag profiling (no user data or network).

Run with the project's Python. All native windows retain their real geometry,
Configure events and z-order work, but every alpha change is forced to zero.
This is a diagnostic script, not a machine-speed assertion in the test suite.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import cProfile
import ctypes
import hashlib
import json
from pathlib import Path
import pstats
import re
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--moves', type=int, default=100)
    parser.add_argument('--ablation', choices=('normal', 'no-resize', 'no-helpers', 'batch-helpers'), default='normal',
                        help='Diagnostic only: omit helper movement to attribute native costs')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Windows/Tk is required')
    if not 1 <= args.moves <= 1000:
        parser.error('moves must be 1..1000')
    import tkinter as tk
    import scriptneko.desktop.renderer as native

    original_attributes = tk.Wm.wm_attributes
    original_sync = native.NativeOverlay._sync_layers
    user32 = ctypes.windll.user32
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.BeginDeferWindowPos.argtypes = [ctypes.c_int]
    user32.BeginDeferWindowPos.restype = ctypes.c_void_p
    user32.DeferWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    user32.DeferWindowPos.restype = ctypes.c_void_p
    user32.EndDeferWindowPos.argtypes = [ctypes.c_void_p]
    user32.EndDeferWindowPos.restype = ctypes.c_bool

    def sync_with_batch(self, event=None):
        result = original_sync(self, event)
        pending = getattr(self, '_profile_native_batch', None)
        if pending:
            batch = user32.BeginDeferWindowPos(len(pending))
            for window, geometry in pending.items():
                match = re.fullmatch(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', geometry)
                width, height, x, y = map(int, match.groups())
                hwnd = user32.GetAncestor(window.winfo_id(), 2)
                batch = user32.DeferWindowPos(batch, hwnd, None, x, y, width, height,
                                             0x0004 | 0x0010 | 0x0200)
                if not batch:
                    raise RuntimeError('DeferWindowPos failed')
            if not user32.EndDeferWindowPos(batch):
                raise RuntimeError('EndDeferWindowPos failed')
            pending.clear()
        return result

    def invisible_attributes(self, *values):
        if len(values) > 1 and values[0] == '-alpha':
            values = ('-alpha', 0.0, *values[2:])
        return original_attributes(self, *values)

    identity = dict(server_id='drag-profile', project_id='fixture',
                    actor_id=1, project_name='Isolated drag profile')
    transport = Mock(handshake=lambda: identity)
    transport.request.side_effect = AssertionError('No network in drag fixture')
    transport.save.side_effect = AssertionError('No save in drag fixture')
    result = {'moves': args.moves, 'ablation': args.ablation, 'visible': False, 'user_preferences': False,
              'renderer_sha256': hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
              'cases': []}
    overlay = None
    with tempfile.TemporaryDirectory(prefix='scriptneko-drag-profile-') as temporary, ExitStack() as patches:
        patches.enter_context(patch.object(tk.Wm, 'attributes', invisible_attributes))
        patches.enter_context(patch.object(tk.Wm, 'wm_attributes', invisible_attributes))
        patches.enter_context(patch.object(tk.Misc, 'focus_force'))
        patches.enter_context(patch.object(native.OverlayController, 'start'))
        patches.enter_context(patch.object(native.OverlayController, 'schedule_poll'))
        patches.enter_context(patch.object(native.NativeOverlay, '_refresh_dictionaries'))
        if args.ablation == 'batch-helpers':
            patches.enter_context(patch.object(native.NativeOverlay, '_sync_layers', sync_with_batch))
        try:
            overlay = native.NativeOverlay('http://127.0.0.1:1', 'b' * 32,
                transport=transport, identity=identity, preferences_root=Path(temporary), language='pl')
            overlay.collapse_header_var.set(False)
            overlay.auto_expand_height_var.set(False)
            overlay._expand_header()
            overlay.root.geometry('760x360+80+140')
            overlay.controller.apply_state(dict(success=True, index=12, total=100,
                entry=dict(id=13, revision=0, project_id='fixture', document_id='scene',
                    speaker='player', source_text='Behind me lies the pitch black ocean.',
                    target_text='Za mną rozciąga się czarny ocean.', target_locale='pl')))

            def settle(seconds=.15):
                deadline = time.perf_counter() + seconds
                while time.perf_counter() < deadline:
                    overlay.root.update()
                    time.sleep(.003)

            for mode in ('editor', 'settings'):
                if mode == 'settings':
                    overlay.root.geometry('760x680+80+140')
                    overlay.toggle_settings()
                settle()
                # Actual drag preserves one initial pointer/window origin.
                overlay._start_drag(SimpleNamespace(x_root=100, y_root=150))
                profiler = cProfile.Profile()
                elapsed = []
                original_helper_geometry = overlay._helper_geometry
                if args.ablation == 'batch-helpers':
                    overlay._profile_native_batch = {}
                    def helper_geometry(window, geometry):
                        if overlay.helper_geometries.get(window) != geometry:
                            overlay._profile_native_batch[window] = geometry
                            overlay.helper_geometries[window] = geometry
                    overlay._helper_geometry = helper_geometry
                elif args.ablation != 'normal':
                    def helper_geometry(window, geometry):
                        if args.ablation == 'no-helpers' or window in overlay.resize_windows.values():
                            return
                        return original_helper_geometry(window, geometry)
                    overlay._helper_geometry = helper_geometry
                cpu = time.process_time()
                start = time.perf_counter()
                profiler.enable()
                for step in range(args.moves):
                    frame_start = time.perf_counter()
                    overlay._drag(SimpleNamespace(x_root=101 + step, y_root=151 + step // 2))
                    overlay.root.update()
                    elapsed.append((time.perf_counter() - frame_start) * 1000)
                move_duration = time.perf_counter() - start
                overlay._helper_geometry = original_helper_geometry
                release_start = time.perf_counter()
                overlay._finish_drag()
                overlay.root.update()
                release_duration = time.perf_counter() - release_start
                profiler.disable()
                duration = time.perf_counter() - start
                cpu = time.process_time() - cpu
                stats = pstats.Stats(profiler)
                interesting = {}
                for key, values in stats.stats.items():
                    path, line, name = key
                    if name in {'_draw', '_resize_request', '_queue_draw', '_layout',
                                '_queue_layout', '__init__', '_helper_geometry', 'wm_geometry',
                                '_sync_layers', '_raise_layers', '_expand_header', 'lift',
                                '_watch_header_pointer', '_render_grayscale_text'}:
                        if name == '__init__' and 'font.py' not in path:
                            continue
                        cc, nc, tt, ct, callers = values
                        interesting[f'{Path(path).name}:{line}:{name}'] = {
                            'calls': nc, 'own_ms': round(tt * 1000, 3),
                            'cumulative_ms': round(ct * 1000, 3)}
                top = sorted(stats.stats.items(), key=lambda item: item[1][3], reverse=True)[:18]
                result['cases'].append(dict(mode=mode, wall_ms=round(duration * 1000, 2),
                    move_wall_ms=round(move_duration * 1000, 2), release_ms=round(release_duration * 1000, 2),
                    resize_handles_restored=all(window.state() == 'normal' and
                        window.geometry() == overlay.helper_geometries[window]
                        for window in overlay.resize_windows.values()),
                    cpu_ms=round(cpu * 1000, 2), p50_frame_ms=round(sorted(elapsed)[len(elapsed)//2], 3),
                    p95_frame_ms=round(sorted(elapsed)[min(len(elapsed)-1, int(len(elapsed)*.95))], 3),
                    max_frame_ms=round(max(elapsed), 3), counts=interesting,
                    top=[dict(function=f'{Path(key[0]).name}:{key[1]}:{key[2]}',
                              calls=value[1], own_ms=round(value[2]*1000, 3),
                              cumulative_ms=round(value[3]*1000, 3)) for key, value in top]))
            result['network_calls'] = transport.request.call_count + transport.save.call_count
            result['all_alphas_zero'] = all(float(window.attributes('-alpha')) == 0 for window in
                [overlay.root, overlay.backdrop, overlay.header_window, overlay.input_shield,
                 overlay.source_shield, *overlay.resize_windows.values()])
        finally:
            if overlay is not None and not overlay.controller.closed:
                overlay.close()
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + '\n', encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
