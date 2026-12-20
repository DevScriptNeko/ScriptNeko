# 0057 — One maintained product across Windows, Linux and offline delivery

Date: 2026-10-23

Status: accepted product architecture. Offline packages have since been built
and exercised on native Windows and Linux. Release-specific acceptance is
recorded separately; this ADR is an architecture decision, not a receipt for
every later package.

## Context

The maintainer requires one ScriptNeko application, not separately developed
desktop, server, online and offline editions. The existing application factory,
HTTP/browser interface, domain services, database migrations and plugin SDK are
already shared. `local` and `team` are launch/access policies of that application.

## Decision

- Maintain one application source tree, one product version from
  `pyproject.toml`, one dependency lock and one release manifest.
- Put one runnable copy of application code/resources in the target `ScriptNeko.zip`.
  Include the supported Windows and Linux runtime directories alongside it.
  Both launchers invoke the same application entry point; neither carries a
  second backend or browser application.
- Keep the complete editable source and build material in
  `system/app/ScriptNeko-source.zip`, beside `app.py`. The installed projection
  keeps the user handbook and required resources; tests and internal documents
  remain available in that source archive. Its exact source inventory and the
  installed file inventory are independently bound by the release manifests.
- Treat offline delivery as packaging: include the interpreter, selected
  production dependencies and local resources. Do not create an offline fork,
  separate database schema or alternate translation workflow.
- Keep `local` and `team` as explicit security/access policies on both supported
  operating systems. A Linux installation is not automatically public, and a
  Windows installation can use the same application for team collaboration.
- Keep platform-dependent operations in adapters/capability checks. Native
  Windows overlays, local dialogs and executable launching do not require a
  duplicate project/editor implementation on Linux. Shared services must not
  import unsupported desktop adapters eagerly.
- Keep remote AI, VNDB, catalogue downloads and tunnels optional integrations.
  Their network requirements do not change the product version or block the
  local import/edit/export workflow. Plugin ZIP installation remains a local
  alternative to a repository download.
- Update the shared application through one release process. Preserve user
  data separately from code; use the same migrations, backup and restore
  contracts. Platform runtime updates change package inputs, not product
  branches. A future smaller updater must retain this same manifest/identity.

## Terms

| Dimension | Meaning | Separate application? |
| --- | --- | --- |
| Windows / Linux | Interpreter, native libraries, launcher and OS adapters | No |
| Local / team | Existing launch/access policy | No |
| Offline package / source bootstrap | Bundled dependencies versus initial online installation | No |
| Enabled / disabled integration | Installed plugin, configuration, permissions and available capability | No |

## Acceptance

The offline builder must fail if a platform input refers to a different product
version, source snapshot or dependency lock. The release manifest must identify
the single shared application snapshot and each supported platform runtime.
Runtime artifacts must not silently replace shared application modules.

Run platform acceptance against the same shared application snapshot: startup,
authentication, local/team boundaries, import/edit/export, plugin loading,
backup/upgrade/restore and optional integration behavior. Test desktop adapters
on the operating system that provides them. One codebase still needs Windows
and Linux tests; this is not separate feature development.

Retain each shipped component's notices and applicable sources. Final offline
runtime/launcher acceptance is separate from the already verified source
bootstrap and game-patch installer. This decision does not modify a license or
authorize publication.

## Implementation anchors

- [Application composition](0003-application-composition.md)
- [Existing CLI](../../src/scriptneko/bootstrap/cli.py)
- [Shared server and launch-policy validation](../../src/scriptneko/bootstrap/server.py)
- [Installation data paths](../../src/scriptneko/bootstrap/settings.py)
- [Release builder](../../tools/build_release.py)
- [Distribution layout and current status](../en/operations/distribution.md)
- [Recovery contract](0011-local-release-recovery.md)
