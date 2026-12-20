# Personal browser notes

## Scope and storage

“My notes” are local to the browser; they do not reach the server,
DB backups or shared project Info. The host module `static/personal-notes.js`
accepts document, config, t and a navigate callback. `dialogue-editor.js`
connects it to the current dialogue and retains global functions used by
themes/mobile: toggleStickyNotes, toggleStickyMaximize, closeStickyMaximize.
The theme owns HTML/CSS; runtime/editor_4.html includes the controller.
Do not copy the controller into a theme package.

An account uses localStorage within the browser origin. Its key is
`scriptneko:notes:v1:` + the JSON array `[installation_id, "account", user_id, project_id]`.
The key is stable across record revisions. New writes use
`{version:2, scope:[...], content:"text", id, parent}`. The two revision fields
are 32-digit lowercase hexadecimal identifiers. The parent is null on the
first write or when updating a legacy `{version:1, scope:[...], content:"text"}`
record. Reading a legacy note leaves it unchanged. Ownership comes
from `browser-scope.js` and host metadata. Account/folder names do not participate
in identity; renaming does not transfer notes to another user/project.
Another installation on the same origin has its own space. Moving to
another origin requires explicitly copying the text. Whether the panel is open is a preference
in a separate key with the `:open` suffix.

A guest uses sessionStorage and scope `[installation_id, "guest", guest_id,
project_id]`. `guest_id` is the session CSRF hash published by the host,
matching the API actor, not the displayed presence label. Reloading the same
tab retains the note; a new account or session does not inherit it automatically.
sessionStorage retention depends on the browser (for example, tab restoration/duplication).
Do not treat closing a tab as guaranteed secure erasure.

Separating keys is UI behavior, not a security boundary between
people sharing a browser profile. Same-origin code, plugins,
devtools and anyone with profile access can read localStorage. Use separate
browser profiles/system accounts for confidential notes. This feature provides neither
encryption, remote access nor protection from a malicious extension.

## Writes, errors and multiple tabs

`personal-note-store.js` separates the shared note from the current tab's unsaved
draft. Each input synchronously writes the draft to sessionStorage under
the note key + `:draft`: exactly `{version:1, scope:[...], base:null|"zapis",
content:"tekst"}`. `base` is the last correctly read complete shared record.
A draft is neither an alternative copy of the shared note nor its second writer.
After a quick reload, the module reads the draft and retries saving if its baseline
still matches the shared note. Success removes only the acknowledged draft;
typing while awaiting the lock remains a newer draft.

Web Locks serializes the baseline check and localStorage write
between tabs. The `browser-storage-lock.js` adapter retains the lock across
a task boundary before read and after write, including when an operation throws.
`MessageChannel` lets the Web Storage snapshot finish before lock release;
resolving a Promise/microtask alone does not ensure this in Firefox. This is neither
a timed delay nor a write retry. The same adapter handles monotonic
comment acknowledgements and wizard drafts. Each tab also sequences its own writes. A detected external
change blocks overwrite and shows two explicit confirmation actions:
save my version or load the saved version (discarding the local draft and invalidating
its pending write). A storage event normally refreshes a clean tab. A dirty tab
retains text and shows a conflict. There is no unlocked-write path.

A Web Lock orders callbacks but another process may still observe a stale
storage snapshot. Each tab remembers the parent of its last write in memory.
When a refresh finds a different revision with the same parent and different
text, the displaced tab journals its text again and reports a conflict. A
deliberate overwrite uses the current revision as its parent, so other clean
tabs adopt it. This check covers concurrent sibling writes while the displaced
tab is active. It cannot restore text from a closed tab or reconstruct a full
revision history.

Shared notes require HTTPS/localhost and a browser with Web Locks. Its absence
has a dedicated message; text remains the tab's draft. Guest notes
have one synchronous tab-session store and do not share account writes.

An invalid/unrelated record, unknown version or read error is not an empty note.
Damaged records are retained; even explicit “Save my version” does not
overwrite damaged/unrelated data. A valid tab draft remains available
even if the shared note is damaged. After a read error, an existing
valid note requires deliberate resolution before overwrite.

A write failure shows “Not saved” and a retry button. Text remains
in the field. pagehide, document hiding and panel closure retry an unsaved
draft. The open preference and controls do not throw when storage is denied.
If the session draft also cannot be persisted, closing the page
may lose text—the UI asks the user to keep the page open and copy it. There is no
server copy; retaining a draft alone does not mean the shared write succeeded.

## Older notes

Historical `editor_notes_FOLDER`, `editor_notes_open_FOLDER` and
`scriptneko.notes.v2:` records (formerly scoped by folder, note type and identity)
remain untouched. Their installation
and owner cannot be established; they do not participate in normal reads.
An administrator with an empty current field can explicitly select a historical record,
inspect its text and copy it to current notes. Historical names/IDs are
source labels only, not target matching. The dialog warns of unknown
ownership; canceling changes nothing. Recovery does not overwrite nonempty
new notes and preserves the original. If content changed during selection
or the store requires resolution, copying is rejected.

## Links and themes

The panel recognizes numeric keys `#54`, `#54.661` and further digit segments.
It first looks for an exact unit_id string in the current file. Only an integer
without a dot has a compatible fallback to dialogue position (1-based). It searches
neither other files nor arbitrary text identifiers. An unknown key
shows a message and leaves the panel open. Success selects the dialogue and collapses notes.
Buttons have listeners and textContent; note text is never HTML.

Existing sticky-* IDs remain the contract. The role=status footer can have
retry/import/conflict buttons; the theme must allow wrapping. Neko
has suitable rules near sticky-ft without a new stylesheet. PL/EN
use shared i18n; other languages have normal English fallback.
No SDK/DOM version or database schema changed.

R02/PERSONAL_NOTES: rebuilding the footer retains focus on the same action
if it still exists (for example, another failed save). When the action disappears,
focus returns to the note field. This covers retry, import and conflict
resolution; updates do not steal focus from outside the footer. Closing from inside
the panel restores its opener, including on desktop. Neko translates
the collapse-button name in PL/EN; its symbol is hidden from assistive technology.

## Verification

`test_personal_notes_ui.cjs` uses only two fixture servers: reload
in the same action as input, dotted-key selection, accounts A/B/A, explicit import,
write/read errors and retry, desktop maximization and mobile panel, two tabs
with a conflict, and a guest session. Historical R02: ten Chromium/Firefox/WebKit scenarios,
including keyboard at 390/1280 px: Enter/Space, retry retaining draft/focus,
a second real tab and conflict, cancel/load saved version,
collapse and return to opener, PL/EN name. These are desktop engines,
not a physical phone keyboard, browser-process killing or a benchmark
of very large notes. Results/logs: PROGRESS; historical results: E11_RESULTS.

## Session cookies and account switching

The account-switching test found that refresh_identity marked a session
modified on every read, even without a role/name change. A delayed
response could set an earlier cookie after a new login. Role/name values now
still come from the DB on every request, but identity refresh alone
preserves the previous session.modified flag.
SESSION_REFRESH_EACH_REQUEST=False was enabled. An ordinary GET refreshes neither the cookie nor
its expiry. Login, logout, CSRF/guest gate and other actual
session changes still write cookies; this is neither a new server session nor
atomic coordination of all concurrent login changes. Session expiry
does not slide because of polling alone; the user may need to log in
again after the cookie's existing validity period.

`test_http_security.py` checks the absence of Set-Cookie for both ordinary
and permanent sessions, plus current administrator rejection after role revocation.
Existing tests still check deactivation, password changes, CSRF and login.

K06c (02.10.2026): store-contract tests and targeted Chromium UI checks also cover
an installation on the same origin, v2 recovery, damaged records,
missing Web Locks, an actual shared lock across three tabs and retention of both
concurrent drafts. These current changes were not accepted on a physical phone
or in Firefox/WebKit; details and evidence are in PROGRESS.
