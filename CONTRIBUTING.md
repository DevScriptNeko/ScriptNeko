# Contributing to ScriptNeko

## License and provenance

Original contributions to the application are accepted under GPL-3.0-only,
unless a component already has an explicit different license. Read
[LICENSING.md](LICENSING.md) before contributing. Existing MIT component
exceptions remain MIT; do not erase their notices or infer a project-wide
permissive license from them.

Only submit material you have the right to contribute. Record the origin,
license, copyright notices and modifications for imported code, fonts, artwork
or generated assets. State when AI assistance or uploaded references were used;
review the result and verify third-party rights. No copyright assignment or
license exception is implied by this contribution guide.

For code additions, use `SPDX-License-Identifier: GPL-3.0-only` in the file's
normal comment syntax unless its component license says otherwise. Never put a
new project header over a third-party notice. Do not contribute original game
assets, private keys or credentials, DRM bypasses, or unreviewed copied parsers.
Provide independent format facts and owned synthetic tests for game plugins.

Before releasing binaries, freeze the exact source, build instructions,
dependency notices and Corresponding Source delivery channel. A passing test or
license scanner does not establish ownership. See the
[licensing audit](docs/development/LICENSING_AUDIT_2026-10-23.md).

Start with [README](README.md), the [V3 feature map](docs/v3/FEATURE_MAP.md),
[V3 architecture](docs/v3/ARCHITECTURE.md) and
[V3 plan](docs/v3/IMPLEMENTATION_PLAN.md). The [development map](docs/development/README.md)
describes service and API foundations; their historical rebuilding plan and
instructions for AI sessions are in [EXECUTION.md](docs/implementation/EXECUTION.md).

## Preparing and scoping a change

1. Prepare a separate checkout and environment following README. Do not use
   the author's database, configuration or logs as fixtures.
2. Choose a specific task, such as E01.1. Check the current code and task
   dependencies. Audit line numbers are historical.
3. Describe the expected behavior, test and data/API impact. Split large changes
   into runnable vertical slices. Do not rewrite unrelated modules.
4. Update the contract, tests and progress log after the change. A new author
   must be able to use the module from its documentation without reading
   private implementation details.

## Code and compatibility rules

- Public interfaces need types, field meanings, errors and a working example.
- Editing and access rules belong in services, not CSS, UI controllers or plugins.
  The [author map](docs/development/README.md) describes current boundaries and public entry points.
- Do not import private tables or the global `app` into the SDK. Maintain one
  current contract and one writer. Move consumers and data, then remove old
  entry points; do not add aliases or parallel representations for compatibility.
  Historical reads belong in explicit migration/import, not ordinary operation.
- A breaking change requires a reason, version and migration instructions.
  Never silently change the meaning of existing manifest fields or settings.
- Record an ADR for decisions affecting durable contracts, dependencies and data.
  Use the [template](docs/adr/TEMPLATE.md).
- Follow `.editorconfig`. Do not reformat entire unrelated files for a small change.
- Ruff checks all active Python for syntax and undefined names. Check the current
  scope in `pyproject.toml`; do not hide errors with `noqa`.
- Do not add dependencies without a specific use. Update `pyproject.toml`,
  refresh `uv.lock`, run tests and regenerate the requirements export:

```sh
uv lock
uv sync --locked
uv export --locked --no-dev --all-extras --no-emit-project --format requirements-txt --output-file requirements.txt
```

Change JS dependencies through pnpm; commit `package.json` and `pnpm-lock.yaml`.
Do not copy `node_modules` or libraries from backups into the code.

## Tests and security boundaries

README contains the baseline commands. For a bug, add a test of the behavior
and the authorized flow, not only a negative status. Migrations require a trial
on a copy and a restart test. Provider tests mock the transport: no real keys,
paid API calls, tunnels or game execution.

`tests/test_plugin_app.py` creates a fresh application and data directory for
each test, without import-time initialization or replacing global paths. New
integration tests use application_fixture or create_app. Legacy unit tests may
still replace module functions; do not run those mocks concurrently in one
interpreter. The two-instance isolation test uses real resources.
Prepare trusted test data with `FixtureData(database)` from `tests/fixture_data.py`;
in application_fixture, `fixture.data()` supplies the current instance path.
Ordinary writes delegate to repositories; direct SQL is only for synthetic
historical/invalid states. Close `connection()` through a `with` context; an
exception rolls back the write. Do not add test seed endpoints to the production
API, SDK or DB facade. The `db_mysql` functions no longer exist. A test of physical
data deletion must read storage rather than a list projection that may only
hide a retired record.
Entry points and import checks are documented in [BOOTSTRAP](docs/development/BOOTSTRAP.md).
New project operations use [ProjectsService](docs/development/PROJECTS.md),
not JSON or private tables. Migrations are append-only; [DATA_MODEL](docs/development/DATA_MODEL.md)
describes the model and DB/output conflict-resolution plan.
Extend file parsers through [Format API 1](docs/development/FORMATS.md).
That contract also covers project languages, safe import and export artifacts.
Native Windows widget tests may be skipped on Linux; that result does not
confirm Windows behavior. [H04](docs/development/H04_RESULTS.md) contains the
full host regression after K01–K07, fixes and targeted rerun results.
Physical phones and visible Windows native/game tests remain separate gates.
For a small change, test its behavior and dependencies; run full backend/Node/UI
suites at the end of a major stage or when a new failure justifies wider coverage.
`pnpm test:v3` checks the new workspace in three browser engines on its own
20237 fixture. `pnpm test:ui` also covers inherited features and error scenarios
on fixtures 20135/20136. Executed V3 test results are in
[ACCEPTANCE.md](docs/v3/ACCEPTANCE.md); historical reports do not replace
acceptance of the current interface.
Pin historical migration tests to their migration version rather than applying
every future migration while continuing to expect the old schema.

For theme changes, run the focused editor contract in three browser engines:

```sh
pnpm test:ui:install:browsers
pnpm test:ui:browsers
```

This covers Neko, Plum and Author Mint: light/dark, 320/390/1280 widths, mobile
panels, focus, saving/loading translations and the browser overlay. It also
checks the migration notice for an unavailable theme. To diagnose one engine,
use, for example, `pnpm exec playwright test tests/test_themes_ui.cjs tests/test_theme_migration_ui.cjs --browser=firefox`.
Installing engines on Linux may require
`pnpm exec playwright install --with-deps chromium firefox webkit`.
Tests create synthetic data and use ports 20135/20136; do not run two UI suites
simultaneously. CI stores the JSON report and screenshots for this contract as
the `browser-contract` artifact. Local result:
[R02_BROWSER_RESULTS](docs/development/R02_BROWSER_RESULTS.md).
Headless WebKit on Windows does not replace Safari on an iPhone, a screen reader,
system Document PiP or the native overlay. Run the full regression at the end
of a major stage; small changes require tests of the affected area.

## Source and data

Do not use `git add -f` on ignored files. For a new root file, update `.gitignore`
and `source-manifest.json`. Check the list:

```sh
uv run --locked python tools/source_snapshot.py list
uv run --locked python tools/source_snapshot.py create .artifacts/source-checkpoint.zip
uv run --locked python tools/source_snapshot.py restore .artifacts/source-checkpoint.zip .artifacts/restored-source
```

The archive and destination directory must not already exist. This is a code
checkpoint, not a backup of the live database. Do not publish it without reviewing
licenses, secrets and content. The allowlist limits files; it does not detect
arbitrary secrets accidentally written into code.

## Change / PR description

State the problem, resulting behavior, task scope, verification, migration/
compatibility and explicit limitations. Example: “Two windows saving the same
revision receive a conflict instead of overwriting it. Checked in web and native.”
Do not claim production readiness solely from passing unit tests.

The repository, checkpoint and tests may be local. LICENSING.md defines the
current license policy; publication still requires a separate owner decision.
Never publish data from the owner's installation.

Frontend: [module boundaries, HTTP client and tests](docs/development/FRONTEND.md).

Themes: [web contract](docs/APPEARANCE.md), [Windows client](docs/development/NATIVE_CLIENT.md),
[Plum example](examples/themes/plum/README.md).
