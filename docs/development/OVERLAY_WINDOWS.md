# System window for the browser overlay — M04ad

[OpenAPI](../../schemas/overlay-windows.openapi.json), [ADR 0032](../adr/0032-overlay-window-ownership.md).
This service controls the frame, opacity, position and closure of a separate
browser window. The Tk/GDI renderer and its device connection have a separate
[contract](DEVICE_CONNECTIONS.md). CSS stays in the theme as
`overlay-editor.css`; communication code belongs to the host, not the theme.

## Window selection in the V3 editor

The window icon in the editor toolbar selects the native renderer for an authenticated
local project member in the `local` profile with a direct
loopback connection. The server confirms launch capability; forwarding headers,
the `team` profile and guests do not receive this permission. The selection saved
in the launcher generator applies to that launcher, not the editor icon.

Other users open Document PiP if their browser supports it.
Without that API, an ordinary separate window opens with the same
project ID, file key and entry ID. This is browser presentation; it does not
call local launch, registration or Windows-style APIs.
Browser overlay can also be selected explicitly in hook options.
Document PiP is always on top through the browser; an ordinary
remote popup retains its system header and normal window rules.
Popup blocking is reported to the user.

The native renderer retains GDI/PhotoImage images during movement.
It recalculates them after content, style or size changes; position does not change
text pixels. Control `Configure` events do not lay out the whole
window. Repeated invalidations share a pending frame
instead of continually postponing execution. Auxiliary-window geometry is
updated only when changed; preference writes remain deferred
and run after a geometry change. A real Windows-control test
checks 40 moves without additional rasterization and correct refresh
after resizing and editing. This is not an FPS measurement over a game.
A separate real-Tk test checks dragging to negative coordinates,
a header above the top edge and restoring saved position.
Preference validation accepts absolute negative Tk coordinates (`+-40`);
the renderer does not turn them into right-edge-relative positions (`-40`).

## Module boundaries

- `services/overlay_windows.py`: current account and project membership,
  strict validation, and calling the window port after the transaction closes.
- `adapters/http/overlay_windows.py`: session, project ID and shared
  direct-loopback checks; normal CSRF/origin protections still apply.
- `adapters/overlay_windows.py`: registration, owner, limits, command
  serialization, initial-binding deadline, safe diagnostics and shutdown.
- `adapters/win32_overlay.py`: this flow's only Win32 calls,
  HWND identity, style, alpha, topmost, movement and asynchronous WM_CLOSE.
- `static/overlay-window-client.js`: one page's state, latest-settings queue,
  bounded wait for window discovery and disposal.
  `dialogue-editor.js` connects the form, dragging and page lifecycle.

Factory constructs the Win32 port only on Windows. Linux can run the entire
application; system-window registration fails with a controlled 400.
The registry belongs to runtime, not a global module. Runtime shutdown
restores bound-window styles but does not close the user's browser.

## API usage

Calls require an active administrator account or a current member
of the specified project. Guest editing, even when logged into an account
without membership, grants no desktop-control permission. The team profile,
remote address/Host and requests with forwarding headers are rejected (403).
`127.0.0.1` behind a tunnel alone is insufficient. This is host policy, not a permission
granted to a plugin through an operation name.

1. `POST /api/v1/projects/{project_id}/local-overlay-windows` with `{}`.
   Response: `success:true`, `window_id` (32 lowercase hex digits), `title`.
2. The client sets its separate window to exactly the received title.
3. `POST /api/v1/projects/{project_id}/local-overlay-windows/{window_id}`:

```json
{"action":"style","opacity":80,"frameless":true}
```

Other bodies: `{"action":"move","x":-1280,"y":100}`,
`{"action":"close"}` and `{"action":"release"}`. No additional fields
or query. Opacity is an integer 40–100, frameless is strictly bool,
and coordinates are integers −32768…32767. Bool is not accepted as a number.
The client chooses neither HWND, PID nor an arbitrary window title.

Acknowledgement contains `success:true`, matching `window_id`, `action` and fields
of the accepted command. Close means WM_CLOSE was sent, not guaranteed closure:
the browser can display a warning or cancel closure. We do not wait for
its response or focus. Release restores original style without closing the window.
Repeated close/release does not search for another window and is a safe no-op.
A different owner of an existing registration receives 404, including for disposal.

The owner is account + CSRF-derived session identifier + project ID.
Neither another session of the same account nor an administrator takes over another owner's window.
Current authorization is checked before every command, including repeats.
After access revocation, an old ID grants no OS access. There is no transaction
spanning SQLite and Windows: a command already authorized and executing
cannot be undone by a later membership change.

## Identity, style and resources

The title contains a random instance ID, not a folder name. The adapter accepts the exact
title or that title with a known Chrome/Edge/Brave/Vivaldi/Opera/Chromium suffix
and the `Chrome_WidgetWin_1` class. Multiple matching windows produce 409.
After the first match it remembers HWND/PID and sets a unique Win32 property
on that window. Windows removes it when the window is destroyed; HWND reuse,
even within the same process, does not inherit the old registration. A lost
bound window is not searched for again. This protects against mistakes and races,
not a malicious process running under the same Windows account.

Original caption/layered/topmost bits and previous alpha/colorkey attributes
are preserved. A window without a caption is not artificially given a frame when
frameless is disabled. Restore changes only bits managed by this adapter.
Close restores appearance in case closure is canceled. A new registration after
reload restores the previous binding of that HWND even after a lost release.
Per-pixel layered windows without readable attributes are rejected.
Movement uses NOSIZE/NOZORDER/NOACTIVATE; styling sets topmost without activation.

An unbound registration expires after 300 seconds. Limits: 16 registrations per
owner and 128 per runtime; expired/lost registrations are removed before registration.
Bound existing windows remain until release/close/shutdown. Registry and serialization
lock are in memory; there is no DB, receipt or outbox event. After restart,
old IDs stop working and the page requires refresh. A process crash does not
guarantee frame/opacity restoration; the window can still be closed through the OS.

## Errors and client lifecycle

400: body/ID/platform; 401: missing/expired account; 403: local policy,
membership, CSRF/origin; 404: project/registration/lost window; 409:
ambiguity; 503: DB/OS/limit/host shutdown. Errors have success/error,
and service errors also have code. Raw system exceptions are not exposed.
`code:window_pending` (404) means the window has not yet been found.
Only this case is retried by the client, up to 10 times every 200 ms; other errors
appear in overlay status without automatic retry.

Appearance and movement are serialized and coalesced to the latest pending value.
Discovery retry does not overwrite a newer setting. Close cancels the queue,
saves a draft through the existing editor mechanism, and immediately closes the popup;
the OS command is sent by the HTTP client with CSRF/keepalive without waiting.
Pagehide sends release; return from BFCache creates a new registration. A late
registration after closure is released without changing the title. The ID is stored in neither
localStorage/sessionStorage, recipes nor configuration.

## Editing and drafts in the web overlay

Standalone starts its own editor; Document PiP uses the parent's runtime.
Both save through [EDITS](EDITS.md), with entry identity bound
to the text field. Navigation and delayed acknowledgement cannot assign
text or save status to the next dialogue. Saving/error status
is translated in PL/EN and has `role=status`; an error preserves the draft for retry
through Ctrl+Enter (also Cmd+Enter).

A standalone opened from the editor saves a recovery copy in the same-origin
parent tab's `sessionStorage`. `EditDrafts.storageForWindow` uses the
`scriptneko-overlay-recovery:` prefix before the existing user/project key.
It neither changes the parent's normal drafts nor shares drafts between
independent parent tabs. It retains content and the complete pending request:
operation ID, revision and project/document/entry identity. Reopening
reads this copy without automatic submission; explicit retry does not create
a new identity for an unacknowledged write. Success also updates the copy.

In parallel it writes its own popup session; if no parent copy exists, it reads
the existing session state. Closing the popup does not wait for networking. Recovery
after closure requires the parent tab to remain open and storage to be available.
A launcher without opener, closed parent or different origin leaves only the popup
session (reload retains the draft; closure may remove it). If quotas are exhausted
or both stores blocked, window memory remains. This is neither a backup nor
a durable disk write; we do not use localStorage for draft content.

Committed parent changes arrive through Socket.IO with a revision and
update a clean popup even when its translation field has focus. An independent
popup draft retains content and defers the remote revision for conflict resolution.
Likewise, a popup commit does not overwrite the parent's draft.

`test_frontend_ui.cjs` covers a real standalone: save, next/
previous dialogue, reload, independent drafts in both windows, offline/close/reopen,
retry of the same write, 503 error and late acknowledgement. The fixture
server rejects writes during failure: unload keepalive can bypass Playwright
routing or wait for network recovery. The PiP test uses a child document
in the parent's runtime; it does not replace system Document Picture-in-Picture.
`test_edit_drafts.cjs` tests account/project/tab isolation and missing,
cross-origin or failed parent storage.

## Conflicts and keyboard

A write remembers the field's document from which it was sent. A 409 conflict shows
comparison in that document; opening PiP alone does not move the main editor's
conflict into the popup. In the parent-runtime variant, closing the popup before a response
can return comparison to the parent's document. Escape and “Back to editing” retain the draft
and restore focus to the same entry's field. Explicit server selection updates
the overlay field; saving an own version removes the unsaved-change marker
only after acknowledgement. We do not change an uncertain request's revision or operation ID;
decisions after a confirmed conflict follow the shared EDITS contract.

The dialog uses native `showModal`, an accessible name and text in `pre`
without HTML interpretation. Initial focus goes to return-to-editing.
Neko supplies dialog styles even in PiP without theme.css, with wrapping
and comparison scrolling in a 360×240 window. The settings panel has bounded
height and scrolling; Escape closes it and restores focus to the settings button,
with an open conflict dialog taking priority. The translation field has a PL/EN
accessible name; the settings button has aria-expanded and a panel reference.

F38.2 in `test_frontend_ui.cjs` checks real 409, all three decisions,
Escape/Enter/Space/Tab/Shift+Tab/Ctrl+Enter, final database reads, the correct
comparison window and low viewports. The parent-runtime document is an empty
same-origin page with a real stylesheet, not system PiP. A separate test
covers settings/navigation/save at 320×240. Acceptance of system PiP and
a physical keyboard/screen reader remains open.

## Migration and acceptance

POST `/editor/{folder}/api/overlay_window`, prefix-based window discovery
and the former runtime style dict were removed. There is no alias. Client/tests use ID-based v1.
The launcher generator still opens a separate Chromium window but no longer scans
processes by project title or sets HWND with its own PowerShell. Regenerate
previously downloaded launchers to remove their old scan. SDK/DOM/SQLite V12
versions are unchanged. No general system-control API was added for plugins.

Tests: `test_overlay_windows.py`, `test_win32_overlay.py` (only owned
synthetic offscreen windows), `test_overlay_window_client.cjs`,
`test_overlay_windows_ui.cjs` and `test_themes_ui.cjs`. The browser test uses
real registration/session but intercepts OS commands; it does not manipulate
the user's desktop. Different browser releases, monitors/DPI and a real game
require separate acceptance; synthetic Win32 does not replace those checks.
