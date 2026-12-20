# Product, documentation and licensing work plan

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Started 2026-10-23. Scope: the current ScriptNeko V3 tree, existing public
contracts and new projects. Existing user data, games and private credentials
are outside the release and are not modified by this work.

Execution results: [changes, evidence and remaining release gates](PRODUCT_DOCUMENTATION_UI_LICENSE_RESULTS.md).

## 1. Establish the evidence before edits

- Inventory every release-allowlisted file, its hash, type, component,
  license/provenance indicators and corresponding documentation topic.
- Separately inventory bundled executables, browser libraries, artwork,
  Python/JavaScript lockfiles, example plugins and archived reference code.
- Read current settings, editor actions, installed-game discovery, profile
  metadata, VNDB enrichment, installer and release/startup implementations.
- Keep an explicit distinction between exhaustive file scanning, manual
  review, functional tests and future distribution plans. No claim of legal
  certainty or release readiness follows from a successful scanner.

## 2. Fix the requested interface surfaces

| Request | Intended change | Verification |
| --- | --- | --- |
| Hidden Global Settings tabs | Accessible compact navigation that keeps every permitted section reachable; responsive fallback and keyboard support | Desktop/mobile, light/dark, long Polish/English labels |
| General settings use of space | Group existing controls by purpose in compact cards; separate application preferences, administration and advanced options; preserve IDs, permissions and save semantics | Rendered layouts and existing settings clients |
| Login decoration | Remove `sn-auth-art`; retain a balanced form/branding layout | Login template and responsive rendering |
| Run game in editor header | Remove the redundant header entry; preserve choosing/launching through Apply Translation | Application/launcher client regression |
| Download files in header | Move the existing action to an icon-only editor action beside Focus/Luna, with tooltip and accessible label | Same download flow, permissions and mobile reachability |
| Installed-game selection | Show recipe-matched games first and collapse games without matches; distinguish candidates from verified fingerprints | Discovery/projection, search, counts, selection and stale/cancel states |
| VNDB profile IDs | Trace current profile→wizard enrichment; offer an explicit metadata fetch when a selected recipe provides an ID | No silent network request, correct ID and selection isolation |
| Translation / AI Chat padding | Consistent spacing, bounded widths and responsive card layout | Both themes and narrow screens |
| Patcher credit | Add a fixed clickable ScriptNeko website attribution inside installer Info | URL handling, localization, rebuilt EXE and existing patch release tests |

No new decorative dashboard metrics or server actions are invented merely to
fill space. Existing data-entry controls remain real settings.

## 3. Produce a concise English Markdown manual

- Use `docs/en/` as the product manual, separate from historical developer
  notes. Provide an index and stable topic paths suitable for a later HTML
  documentation site at `docs.scriptneko.com`.
- Inspect the information architecture of LunaTranslator's documentation as
  a reference for navigation only; do not copy text, artwork or styling.
- Cover getting started, installation and updates, projects/import/export,
  editor, graphics, tasks, terminology, characters, collaboration, AI chat,
  AI teams, providers, permissions, MCP, plugins/profiles, Luna/overlays,
  game application, patchers, settings, backup, diagnostics, troubleshooting,
  server operations, contributing and licensing.
- Keep pages task-oriented: purpose, prerequisites, short steps, limits and
  links. Mark unavailable/planned behavior plainly. Check every documented
  command and link against the code or an explicit proposed contract.
- Build an index/coverage check so missing topics, broken local links and
  untranslated new pages are visible before completion.

## 4. Define one product release across Windows and Linux

- Audit the current online source-bootstrap release and actual Windows-only
  components before promising an offline bundle.
- Specify a single source tree, version, configuration/data model and release
  manifest. Separate OS launch/runtime adapters instead of maintaining two
  application editions.
- Describe the intended `ScriptNeko.zip`: Windows `ScriptNeko.exe`, bundled
  runtime/dependencies, shared application/resources, notices and source
  information. Identify reproducibility, signatures, update and clean-machine
  acceptance work still required.
- Recommend a Linux server path from the same release/source, including
  headless startup, volumes, reverse proxy, HTTPS and native-feature limits.
  Explain honestly when a Linux runtime/container requires a platform build
  or an initial download; a Windows EXE cannot serve as a Linux executable.
- Keep existing supported launchers working. Do not label the present online
  bootstrap as a finished offline distribution.

## 5. Audit and apply GPL policy within verified ownership

- Treat GPL-3.0-only as the requested default for original ScriptNeko code;
  retain third-party notices and explicitly licensed exceptions.
- Verify the official GPL text, compatibility guidance and distribution/source
  duties. Explain that GPL permits commercial use and does not impose AGPL's
  network-source requirement.
- Inspect all allowlisted files and installed/locked dependencies, bundled
  binaries, generated files, fonts/artwork and copied vendor assets. Record
  evidence, unresolved ownership, license conflicts and release blockers.
- Add project-level license/metadata/contribution/distribution guidance only
  where the user can license the material. Do not erase foreign notices or
  claim that re-labeling a dependency changes its license.
- Include Corresponding Source, build scripts and third-party notices in the
  distribution design. Standalone patcher licensing needs an explicit audit,
  not an assumption that its executable has the application's notices.

## 6. Integrate and verify

- Run targeted client, template, service and installer tests for changed
  behavior; perform visual checks on controlled fixture data.
- Validate manual navigation, local links, source coverage, release exclusion
  rules, plugin/theme contracts and architecture boundaries.
- Rebuild a touched native patcher after final source changes and verify its
  source fingerprint, licensing receipt, Info link and real CLI smoke test.
- Finish with a short results index: completed changes, manual location,
  licensing findings and concrete remaining offline/Linux release gates.
- Do not publish a site, repository, release or patch automatically.

Private receipts and file-level audit ledgers belong under
`.artifacts/product-docs-license-20261023/`; reviewable policies and concise
findings belong in the repository. The plan is updated as evidence changes.
