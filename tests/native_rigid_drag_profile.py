"""Invisible, isolated real-Tk comparison of sequential and rigid HWND moves.

This diagnostic intentionally patches only its own fixture. It never starts the
overlay transport, writes user preferences, launches a game, or shows a window.
Run on Windows with the project's Python; results describe this host, not a
portable frame-rate guarantee.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import ctypes
from ctypes import wintypes
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--moves', type=int, default=120)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if sys.platform != 'win32' or not 1 <= args.moves <= 1000:
        parser.error('Windows and 1..1000 moves required')
    import tkinter as tk
    import scriptneko.desktop.renderer as native

    user32 = ctypes.windll.user32
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.BeginDeferWindowPos.argtypes = [ctypes.c_int]
    user32.BeginDeferWindowPos.restype = wintypes.HANDLE
    user32.DeferWindowPos.argtypes = [wintypes.HANDLE, wintypes.HWND, wintypes.HWND,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.DeferWindowPos.restype = wintypes.HANDLE
    user32.EndDeferWindowPos.argtypes = [wintypes.HANDLE]
    user32.EndDeferWindowPos.restype = wintypes.BOOL
    original_attributes = tk.Wm.wm_attributes
    original_sync = native.NativeOverlay._sync_layers

    def invisible_attributes(self, *values):
        if len(values) > 1 and values[0] == '-alpha':
            values = ('-alpha', 0.0, *values[2:])
        return original_attributes(self, *values)

    def sync_outside_move(self, event=None):
        if getattr(self, '_profile_rigid_active', False):
            return
        return original_sync(self, event)

    def hwnd(window):
        return user32.GetAncestor(window.winfo_id(), 2)

    def rect(handle):
        value = wintypes.RECT()
        if not user32.GetWindowRect(handle, ctypes.byref(value)):
            raise ctypes.WinError()
        return [value.left, value.top, value.right, value.bottom]

    identity = dict(server_id='rigid-profile', project_id='fixture', actor_id=1,
                    project_name='Invisible rigid drag diagnostic')
    transport = Mock(handshake=lambda: identity)
    transport.request.side_effect = AssertionError('No network allowed')
    transport.save.side_effect = AssertionError('No saves allowed')
    result = dict(moves=args.moves, visible=False, user_preferences=False,
        renderer_sha256=hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(), cases=[])

    with tempfile.TemporaryDirectory(prefix='scriptneko-rigid-profile-') as temporary, ExitStack() as patches:
        patches.enter_context(patch.object(tk.Wm, 'attributes', invisible_attributes))
        patches.enter_context(patch.object(tk.Wm, 'wm_attributes', invisible_attributes))
        patches.enter_context(patch.object(tk.Misc, 'focus_force'))
        patches.enter_context(patch.object(native.OverlayController, 'start'))
        patches.enter_context(patch.object(native.OverlayController, 'schedule_poll'))
        patches.enter_context(patch.object(native.NativeOverlay, '_refresh_dictionaries'))
        patches.enter_context(patch.object(native.NativeOverlay, '_sync_layers', sync_outside_move))
        overlay = native.NativeOverlay('http://127.0.0.1:1', 'b' * 32,
            transport=transport, identity=identity, preferences_root=Path(temporary), language='pl')
        try:
            overlay.collapse_header_var.set(False)
            overlay.auto_expand_height_var.set(False)
            overlay._expand_header()
            overlay.root.geometry('760x360+80+140')
            overlay.controller.apply_state(dict(success=True, index=12, total=100,
                entry=dict(id=13, revision=0, project_id='fixture', document_id='scene',
                    speaker='player', source_text='Behind me lies the pitch black ocean.',
                    target_text='Za mną rozciąga się czarny ocean.', target_locale='pl')))

            def settle(seconds=.12):
                deadline = time.perf_counter() + seconds
                while time.perf_counter() < deadline:
                    overlay.root.update()
                    time.sleep(.003)

            for mode in ('editor', 'settings'):
                if mode == 'settings':
                    overlay.toggle_settings()
                for strategy in ('sequential', 'rigid'):
                    overlay.root.geometry(f'760x{360 if mode == "editor" else 680}+80+140')
                    settle()
                    overlay._start_drag(SimpleNamespace(x_root=100, y_root=150))
                    overlay.drag_surfaces_suspended = True
                    for window in overlay.resize_windows.values():
                        window.withdraw()
                    overlay.root.update()
                    windows = [(name, window) for name, window in (
                        ('root', overlay.root), ('backdrop', overlay.backdrop),
                        ('header', overlay.header_window), ('source', overlay.source_shield),
                        ('input', overlay.input_shield), ('divider', overlay.source_divider_window))
                        if window.state() != 'withdrawn']
                    group = [(name, window, hwnd(window), rect(hwnd(window))) for name, window in windows]
                    root_start = rect(hwnd(overlay.root))
                    children = [(name, widget.winfo_id(), rect(widget.winfo_id())) for name, widget in (
                        ('source_container', overlay.source_container),
                        ('translation_container', overlay.translation_container))
                        if widget.winfo_ismapped()]
                    overlay._profile_rigid_active = strategy == 'rigid'
                    timings, move_timings = [], []
                    mismatches = []
                    immediate_tk_mismatches = 0
                    immediate_group_mismatches = 0
                    cpu_start = time.process_time()
                    start = time.perf_counter()
                    for step in range(args.moves):
                        # Cross the upper-left virtual desktop origin.
                        dx, dy = step - 140, step // 2 - 190
                        frame = time.perf_counter()
                        if strategy == 'rigid':
                            batch = user32.BeginDeferWindowPos(len(group))
                            if not batch:
                                raise ctypes.WinError()
                            for name, window, handle, initial in group:
                                batch = user32.DeferWindowPos(batch, handle, None,
                                    initial[0] + dx, initial[1] + dy, 0, 0,
                                    0x0001 | 0x0004 | 0x0010 | 0x0200)
                                if not batch:
                                    raise ctypes.WinError()
                            if not user32.EndDeferWindowPos(batch):
                                raise ctypes.WinError()
                        else:
                            overlay._drag(SimpleNamespace(x_root=100 + dx, y_root=150 + dy))
                        move_timings.append((time.perf_counter() - frame) * 1000)
                        if strategy == 'rigid':
                            immediate_root = rect(hwnd(overlay.root))
                            if [overlay.root.winfo_x(), overlay.root.winfo_y()] != immediate_root[:2]:
                                immediate_tk_mismatches += 1
                            immediate_delta = (immediate_root[0]-root_start[0], immediate_root[1]-root_start[1])
                            for name, window, handle, initial in group:
                                current = rect(handle)
                                if current[:2] != [initial[0]+immediate_delta[0], initial[1]+immediate_delta[1]]:
                                    immediate_group_mismatches += 1
                        overlay.root.update()
                        timings.append((time.perf_counter() - frame) * 1000)
                        current_root = rect(hwnd(overlay.root))
                        actual_delta = (current_root[0] - root_start[0], current_root[1] - root_start[1])
                        for name, window, handle, initial in group:
                            current = rect(handle)
                            expected = (initial[0] + actual_delta[0], initial[1] + actual_delta[1])
                            if tuple(current[:2]) != expected:
                                mismatches.append(dict(step=step, layer=name, actual=current[:2], expected=expected))
                        for name, handle, initial in children:
                            current = rect(handle)
                            expected = (initial[0] + actual_delta[0], initial[1] + actual_delta[1])
                            if tuple(current[:2]) != expected:
                                mismatches.append(dict(step=step, child=name, actual=current[:2], expected=expected))
                    duration = time.perf_counter() - start
                    cpu = time.process_time() - cpu_start
                    last_before_release = dict(native_root=rect(hwnd(overlay.root)),
                        tk_xy=[overlay.root.winfo_x(), overlay.root.winfo_y()],
                        tk_geometry=overlay.root.geometry())
                    overlay._profile_rigid_active = False
                    release = time.perf_counter()
                    original_sync(overlay)
                    overlay._finish_drag()
                    overlay.root.update()
                    release_ms = (time.perf_counter() - release) * 1000
                    last_after_release = dict(native_root=rect(hwnd(overlay.root)),
                        tk_xy=[overlay.root.winfo_x(), overlay.root.winfo_y()],
                        tk_geometry=overlay.root.geometry())

                    def percentile(values, percentage):
                        return round(sorted(values)[min(len(values)-1, int(len(values) * percentage))], 3)

                    result['cases'].append(dict(mode=mode, strategy=strategy, layer_count=len(group),
                        initial_root=root_start, root_wrapper_diff=[root_start[0]-80, root_start[1]-140],
                        wall_ms=round(duration*1000, 2), cpu_ms=round(cpu*1000, 2),
                        p50_frame_ms=percentile(timings, .5), p95_frame_ms=percentile(timings, .95),
                        p50_move_ms=percentile(move_timings, .5), p95_move_ms=percentile(move_timings, .95),
                        release_ms=round(release_ms, 3), final_before_release=last_before_release,
                        final_after_release=last_after_release, position_mismatch_count=len(mismatches),
                        immediate_tk_mismatch_count=immediate_tk_mismatches,
                        immediate_group_mismatch_count=immediate_group_mismatches,
                        mismatch_examples=mismatches[:4],
                        handles_restored=all(window.state() == 'normal' for window in overlay.resize_windows.values())))
            result['network_calls'] = transport.request.call_count + transport.save.call_count
            result['all_alphas_zero'] = all(float(window.attributes('-alpha')) == 0 for window in
                [overlay.root, overlay.backdrop, overlay.header_window, overlay.input_shield,
                 overlay.source_shield, overlay.source_divider_window, *overlay.resize_windows.values()])
        finally:
            overlay.close()
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + '\n', encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
