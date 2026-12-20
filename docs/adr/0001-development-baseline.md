# ADR 0001 — Reproducible development environment for the existing application

## Current reading — 2026-10-27

This records the E00 development baseline. The original stage-specific decisions
below are historical. The current `pyproject.toml` enables packaging and requires
CPython 3.14.8 or later within 3.14; `.python-version` selects 3.14.8. The Gemini
SDK is an optional extra, rather than a base dependency. Node 24 and the pinned
pnpm version remain declared in `package.json`. Current setup and distribution
instructions are in the [installation guide](../en/getting-started/installation.md).

- Status: accepted
- Date: 10.09.2026
- Tasks: E00.2–E00.4

## Context

The application runs from source in a flat directory alongside data and secrets.
There was no VCS, lockfile or setup guide. Python tests have isolated fixtures,
but UI tests imported Playwright from backups and required Edge to be started
manually.

## Decision

The development environment uses Python 3.14.x (the current environment's version),
Node 24.x, uv 0.12.12 and pnpm 11.19.0. Python support is deliberately narrow:
expand it after testing rather than promising compatibility with untested
interpreters. `pyproject.toml` owns requirements, `uv.lock` contains the complete
dependency resolution, and `requirements.txt` is a generated export for pip
compatibility.

Keep `tool.uv.package=false` until E02. Do not automatically package every
workspace directory through setuptools discovery at this stage.
This mode has [explicit uv support](https://docs.astral.sh/uv/concepts/projects/config/).
Development installation uses [locked dependencies](https://docs.astral.sh/uv/concepts/projects/sync/).

UI tests use the local Playwright dependency and installed Chromium. Their
fixture starts and stops the [Playwright webServer](https://playwright.dev/docs/test-webserver).
It never takes over an existing server. All data is synthetic.

Local VCS and the source checkpoint use an allowlist. Private game recipes,
samples, the `play-game.bat` launcher, binaries, logs, databases and backups are
excluded. This is not yet an installer or a guarantee of publication rights.

## Alternatives

- Loose requirements and manual setup do not reproduce dependency versions.
- Packaging all of `src/` now would mix environment setup with E02's import refactoring.
- Docker as the only environment would omit the native Windows overlay.
- Requiring Edge on every host would unnecessarily bind UI tests to the OS browser.

## Consequences and migration

The `.venv` environment does not change the dependencies of an installation
already running. The application's old entry point stays unchanged. The Gemini
SDK remains a base dependency for compatibility with existing tests; E07/E10
will separate provider profiles. No global Git configuration or remote
repository is added. New root-level files require allowlist and `.gitignore`
updates.

## Verification

Run tests in a fresh `.venv`, the Node SDK tests and E2E tests with a managed
fixture. Restore the checkpoint into a new directory and run tests without
access to backups. The E00 report explicitly distinguishes local results from
CI that has not run.
