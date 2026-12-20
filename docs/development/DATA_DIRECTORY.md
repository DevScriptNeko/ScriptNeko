# K04 — unambiguous installation selection

The sole resolver is `DataPaths.select` in
[bootstrap/settings.py](../../src/scriptneko/bootstrap/settings.py).
It reads neither configuration nor DB, creates no directories and does not search
for old installations beside code. There is no `legacy_root` parameter.

Precedence:

1. `data_dir` argument / CLI `--data-dir` / PowerShell `-DataDir`.
2. `SCRIPTNEKO_DATA_DIR` environment variable.
3. Windows V3:`%LOCALAPPDATA%/ScriptNekoV3/data`, or without LOCALAPPDATA,
   `~/AppData/Local/ScriptNekoV3/data`. Linux V3:`$XDG_DATA_HOME/scriptneko-v3`,
   or without XDG_DATA_HOME,`~/.local/share/scriptneko-v3`.

An explicitly empty/whitespace value is an error, including the environment
variable; it does not select another installation. Resolver expands `~` and
returns an absolute path. Relative arguments use caller CWD, not the code
directory. Services/shortcuts should pin absolute paths.

## Entry points

- `create_app` resolves the directory before locking/opening data.
- `app.py --print-data-dir` only prints/exits. It works without app dependencies
  (`python -S`), imports no installation configuration and creates no lock/DB.
- Normal CLI/administrator bootstrap prints the selected path before
  initialization, including before asking for the first password.
- `Start.ps1` asks this resolver, then passes the same explicit result to
  bootstrap/server. It has no independent default. Python/PowerShell communication
  uses UTF-8, including non-ASCII paths.
- `Install.ps1` installs code/runtime only. It neither selects nor moves data;
  final instructions explain selection and explicit upgrade-directory requirements.
- Offline `installation.py backup/diagnose` still requires `--data-dir` and
  normalizes through the same resolver without implicit environment selection.
  Restore/upgrade require an explicit new destination and validate its exact
  restored `data/`. Missing arguments cannot back up an accidental installation.

Standalone native-client preferences are separate device storage, not server-DB
selection. A server-launched client receives that server's concrete directory
through the existing launcher contract.

## Upgrading data

K04 changes neither data format nor SQLite schema; it removes old-location
discovery. Before changing code, the operator identifies current data and backs
it up. The old location may still be selected explicitly, or a copy prepared by
upgrade can use `<candidate>/data`. No automatic copy, merge or path persistence
inside release code occurs.

Startup without flag/environment uses the system default even with old files
beside code; it may be a new installation. Inspect `--print-data-dir` with the
same argument/environment the server will receive before starting, and update
shortcuts/services. [Operator/backup/upgrade procedures](../OPERATIONS.md).

## Verification

[test_data_paths.py](../../tests/test_data_paths.py) checks precedence, empty
values, Windows/Linux defaults, no inspection writes, foreign CWD, ignored old
synthetic beside-code DB, explicit account preservation, bootstrap/offline tools.
Actual PowerShell launches Unicode-path wrappers whose consumers record passed
arguments instead of starting servers/asking passwords. Separate bootstrap
tests launch real HTTP and verify selected-data output.

Windows/Linux results and limits:[PROGRESS](../implementation/PROGRESS.md).
The private installation is not a fixture.
