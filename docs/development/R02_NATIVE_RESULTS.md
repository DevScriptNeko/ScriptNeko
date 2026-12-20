# R02 — native Windows overlay workflow

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Exact original retained in the maintainer's 2026-10-26 documentation archive. Dated results below distinguish native controls from visual/in-game acceptance.

## Current-API reacceptance, 2026-10-03

**42 focused tests PASS, 39.824 s, no skips**, Windows 11, base commit bfaf73a: native_workflow, win32_overlay, native_overlay_theme, overlay_close, native_client, native_reads. After K00–K07/H04, Local Device API 2/SQLite V31. All 11 native cases skipped by H04 also passed: 4 real Tk/Waitress, 5 Win32,2 Tk control/theme cases. Launcher receives canonical project ID, starts a separate process, preserves preference identity and never puts tokens in window titles. Handshake project checks, revocation, reconnect, autosave, Unicode, empty target/export, themes, offline/restart/reopen and lost-ACK retry pass.

Win32 tests create only owned off-monitor windows without activating them, checking title/class match, ambiguity, opacity/frame, movement/style restoration, nonwaiting close/focus and stale-binding invalidation. Tk presentation is hidden but widgets/event loop are real. UI mutex covers tests/cleanup. No existing data, game, paid API or 20133. No new production defects; visual assessment, real keyboard, DPI/monitors, game/system dictionary remain open. Log: r02-native-v31.log.

## Earlier acceptance and fixes, 2026-10-01

**35 focused tests PASS, 44.861 s, no skips, Tcl errors or unhandled thread exceptions**. Windows 11 x64, CPython 3.14.3, Tk 8.6.15; real Tk and HTTP to separate local application process with new accounts/DB/preferences.

Fixed destruction-triggered Configure/FocusOut timers created after first cleanup; pre-fix test found 2 remaining timers, post-fix none. Fixed HTTPResponse.close/readline SSE race causing worker AttributeError by synchronizing transport read/close; blocking remains worker-only and UI never waits for network. Controlled blocked-read regression reproduced then passed. API, schema, themes and preference migration unchanged.

Real Tk/NativeTransport/SSE/Waitress/SQLite scenarios covered multiline Unicode/autosave Modified event, unsaved-text theme change, font/navigation, second-client SSE change, close/reopen preferences, empty-target DB/export with identical source; server stop/offline draft+operation ID/close/restart/new renderer/retry; and committed HTTP with deliberately lost response, retained command, idempotent receipt without extra revision or false conflict. Checked closes <0.8 s and zero Tcl timers after close. Exceptions/processes/ports are checked; not a load benchmark or physical power failure. Ruff/diff PASS; full backend/Node/UI not repeated.

Final log: r02-native-verified.log. Pre-fix timer/stream logs and initial fixtures retained. Earlier unittest-OK workflow log contained an SSE exception and was not accepted as final evidence. Fixture SQLite cleanup/port-wait bugs were also corrected. An initial real native_overlay process displayed/read two dialogues, but computer-use tools did not expose its window; that did not establish visual acceptance. No game/real keyboard/DPI/system-dictionary acceptance is implied.

## Recorded command examples

```text
python -m unittest discover -s tests -p test_native_workflow.py -v
python -m unittest discover -s tests -p test_native_overlay_theme.py -v
python -m unittest discover -s tests -p test_overlay_close.py -v
python -m unittest discover -s tests -p test_native_client.py -v
python -m unittest discover -s tests -p test_native_reads.py -v
```
