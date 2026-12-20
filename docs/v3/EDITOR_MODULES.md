# Editor module integration: 6 October 2026

Historical English summary prepared on 26 October 2026. Original `docs/v3/EDITOR_MODULES.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `c5f115d9384c343c38ca2e4c6fa1e7f0c52a0f1edcc6850556c2244facc3854f`. This records the dated implementation, not new release acceptance.

Four synthetic Chromium flows used public ScriptNekoEditor actions/DOM/events/APIs, never private controllers: mobile file/filter/navigation/status/text/save/suspend; desktop comment/history/PNG annotation/upload/gallery/delete; two-account presence/wave/DM/notification/notes; browser overlay options/reopen/save/close with native routes blocked.

They found stale history refresh and own status ACK being mistaken for remote change. The fix accepted metadata only with matching identity/exact base/allowed revision/unchanged text/no competing text or newer remote entry, atomically preserving a newer draft. Text intents waited for their own pending metadata; uncertain results stopped dispatch and confirmed locks retained unsent drafts, including pagehide. Ordinary broadcasts still required conflict resolution.

The record reports 52 focused Node passes including seven metadata-barrier cases, strict types PASS and 4/4 Chromium flows (31.8 s), followed by a targeted mobile rerun after direct-save correction. It did not claim the full three-engine gate or physical Tk/native-theme acceptance. Fixtures 20236/20238 owned temporary data and restored edits/roles/attachments; no private server, paid model, tunnel or native command was used. Current lifecycle details: [Startup](EDITOR_STARTUP.md).
