# Device pairing and launch — M04r

Authenticated-browser operations, separate from bearer-only device APIs.
[OpenAPI](../../schemas/device-connections.openapi.json),[native read](NATIVE_READS.md),
[native write](NATIVE_EDITS.md),[Luna client](LOCAL_DEVICE_SDK.md).

## HTTP

All require session, CSRF, active account/current membership or admin, direct
loopback/local profile. Forwarding, external Origin, team profile rejected. Guest
editor access cannot pair/start processes; device bearer never substitutes session/CSRF.

| Method/path | Body | Result |
|---|---|---|
|POST project local-devices/credentials|scope hook/native/luna-launch|success, token, expires_in; hook also hook_client|
|DELETE project local-devices/credentials|empty/{}|success; revoke all scopes for current account/project|
|POST project local-devices/native-launch|language|success after process spawn/registration|
|POST project local-devices/luna-launch-intent|token|success for a current luna-launch capability belonging to this browser actor/project; starts no process|
|GET project local-devices/luna-installation|none|supported, installed, state, folder_name, executable_path; no credential|
|POST project local-devices/luna-installation|empty/{}|native Luna folder selection/install; also cancelled, installed_now|

Every project route is under /api/v1/projects/{project_id}/.

### Browser Luna connection intent

An ordinary editor visit starts disconnected even if legacy browser storage has
`hook_enabled=1`. Host, port, matching and launcher settings remain preferences;
connection intent belongs to the current page session. The manual toggle connects
once. A disconnected explicit session retries a failed transport at most three
times, with backoff; manual disable, suspension and disposal cancel retries and
detach the old socket callbacks. Resume requires a fresh manual connection.

Generated BAT launchers retain the chosen Luna executable and Exec identity and
include a signed, revocable `luna-launch` capability in `#luna_launch=...`. The editor
removes this fragment before a session/CSRF-protected local validation request.
Only an accepted current-actor/project launcher capability may enable that page once;
an ordinary query flag or overlay flag cannot enable Luna. Manual choices and
page suspension supersede delayed validation. Launchers made before this intent
was introduced need to be downloaded again for automatic browser hook connection.
The capability is reusable by the BAT, follows the existing 30-day expiry and
revocation rules, and cannot authorize hook translation or native device APIs.
Hook/native credentials cannot authorize launcher startup. The fragment is never
sent as an HTTP URL, but its token has only connection-intent authority even if
browser history retains the original address.

### Luna folder installation

Windows-local only; browser supplies no path. Selected folder needs valid
LunaTranslator.exe/existing userconfig. Installer writes generated current
account/project client to userconfig/selfbuild.py, never launches EXE. Native picker
uses captured browser window and closes on shutdown.

Private <data>/luna-installations/installations.sqlite3 stores installation
credential, file checksum, directory identity/local path. Not portable project DB/
ZIP and must not be shared. Public results expose only state/selected local EXE
data. Installed requires matching file/directory/still-valid credential; deletion,
modification, expiry/revocation detected next read. GET opens no picker/repairs nothing.

Reselecting valid installation creates no token/rewrites nothing. Explicit
reselection may refresh expired/revoked client only when DB proves unchanged file
belongs to same account/project. Foreign/modified selfbuild.py gives409, no overwrite.
New client writes exclusive temporary file, flushes, publishes atomically without
replacement. Windows renames same open handle; working-path substitution cannot
authorize publication. DB intent recognizes complete file after request interruption.
Refresh verifies/writes through same sharing-locked handle, restoring prior bytes
on write error. Mid-refresh process death can leave changed state, never reported
installed or used to authorize overwrite. Links, reparse points, hardlinks grant
no write authority. Reauthorize after picker and immediately before write.
test_luna_installation uses only temporary dirs/synthetic picker/EXE.

No query, user_id, folder, URL, interpreter/helper path or process options accepted.
Pair needs exactly scope; empty commands reject nonempty forms/fake text/plain JSON.
URL owns project identity, current session actor. Server issues credentials; UI
never reconstructs tokens/project IDs from folder names. Browser projectApi/
shared HTTP supplies CSRF. Credentials/errors/all responses no-store. Issuance
does not revoke prior tokens; launch response/argv contain none.

Errors400 contract,401 absent/expired session,403 access/CSRF/connection,404 project,
503 DB/revocation-generation save/shutdown/process/helper unavailable. Spawn
failures expose no paths/environment. Middleware may omit code; service errors
include it. No automatic lost-response retry: pair issues another token, DELETE
revokes current generation, launch may start another helper. Existing native
server/project/actor lock prevents independent duplicate session windows.
User retries explicitly; timeout never proves no effect.

## Responsibility split

- services/device_connections.py: commands, current project-account/grants, scope,
  pairing/revocation/start result.
- adapters/http/device_connections.py: browser/session, loopback, query/body;
  project_session maps actor/errors, HTTP filter enforces CSRF.
- adapters/device_credentials.py: shared signature/expiry/password stamp/revocation
  used by native/hook/launcher purposes. Root local_devices.py removed M04 s.
- adapters/native_launcher.py: interpreter/helper/environment/Popen, process
  registration shared with lifecycle.
- Bootstrap injects configuration, credential/project UoW, password stamp, Luna
  generation/process resources. Credential adapter imports no Flask/legacy DB.

DeviceCredentials.issue is internal signing port, not pairing authorization;
caller first authorizes project. Devices only validate with current account,
password, membership/generation. Bad signed-claim types rejected before DB lookup.

## Tokens and process ownership

local-device-v2 uses separate salt, claims user_id/project_id/scope/stamp/generation,
30-day validity. Catalog ID only. Issue rechecks project/membership; old tokens
rejected,[repair pairing](LOCAL_DEVICE_SDK.md). Configuration2 clears old generations
once; SQLite/preference/draft keys unchanged. Revoke writes new random generation
under hash(user_id: project_id). Per-instance lock protects read-modify-write from
losing another project's revoke. Save failure never success; other accounts/
projects unaffected.

NativeLauncher selects pythonw when available/fixed host helper,--project-id,
no folder argument. Base URL from server settings, numeric IPv4/[::1]/port.
Token/data directory only in child environment. Popen no shell/Windows console.
Spawn+runtime.processes registration share lifecycle lock; shutdown cannot
snapshot between them. Normal runtime cleanup owns child. Spawn success does
not accept game/Tk correctness.

## Editor, migration and tests

Native/selfbuild/revoke/launcher-download controls use v1/project_id only.
Shared UI lock blocks parallel actions; finally restores after error. Invalid
token/missing hook_client stops download, never generates undefined content.
Generated selfbuild.py/BAT intentionally contain credential; never store in URL/
localStorage or commit examples. BAT passes token through environment and is
not executed in tests.

Removed old editor local_credentials POST/DELETE/native_overlay/launch, no aliases.
Refresh editor. M04 s also removes hook_translate; redownload selfbuild.py because
old clients call retired route. [Hook/matcher](HOOK_LOOKUP.md).
Tests: device-connections HTTP/token/scope/ACL/CSRF/revoke/IPv6/save-spawn errors/
shutdown race; UI download/actual bearer-revoke/error/retry/action lock; TM Python/
BAT generation, native/SDK regressions. [Results/environment limits](../implementation/PROGRESS.md).

## Credential-read ownership — M06.2a

`DeviceCredentials(config, work, stamp)` receives explicit-installation
DeviceCredentialsWork transaction factory. Issue reads CredentialsRepository;
validation reads account/ProjectsRepository membership in one SQLite snapshot.
No db_mysql/global DB path/separate account/grant callbacks. Revocation after
snapshot starts does not change that ongoing read; next validate rejects.
Operation services still check their own current ACL. Token generation remains
Config/revoke-lock state, not SQLite transaction. SinceK03 both credential/project
repositories are needed even on issue. Private credential records must never
serialize into HTTP responses.
