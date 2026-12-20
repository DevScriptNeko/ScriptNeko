# Contributing and checks

[Manual index](../README.md) · [Architecture](architecture.md)

Read CONTRIBUTING (`CONTRIBUTING.md` in the source archive) and
LICENSING (`LICENSING.md` in the source archive) first. Original application contributions
use GPL-3.0-only; explicit component exceptions and third-party notices remain
in force. Record provenance for code, artwork, fonts and AI-assisted material.

## Prepare a change

1. Use a separate checkout and synthetic data directory.
2. Identify the owning service, public contract, UI controller and relevant
   tests in the [source map](../reference/source-map.md).
3. Describe the expected behavior and permissions before changing a writer.
4. Keep one canonical implementation; do not add a compatibility alias or
   duplicate state store merely to avoid updating consumers.
5. Update schemas, types, locales and the corresponding manual page with the
   implementation. Mark planned work explicitly.

## Development tools

Use a final Python 3.14 release from 3.14.8 onward, Node 24 and the
`packageManager` version in `package.json` (pnpm 11.19.0). The CI workflow
uses uv 0.13.0. Install the locked dependencies from the source root. The
Node controller tests also need Playwright's Chromium browser.

```sh
uv sync --locked --extra mcp --extra game-assets
pnpm install --frozen-lockfile
pnpm vendor:check
pnpm test:inventory
pnpm exec playwright install chromium
uv run --locked python tools/check_architecture.py
uv run --locked python tools/check_http_surface.py
uv run --locked python tools/check_plugins.py --load
uv run --locked --extra game-assets python tools/build_folder_discovery.py --check
uv run --locked python tools/check_themes.py --require-contract
uv run --locked python tools/check_native_overlay_themes.py
uv run --locked python tools/check_locales.py
uv run --locked python tools/check_manual.py --all-docs
uv run --locked python tools/check_manual.py --profile user
pnpm test:types
pnpm test
```

Run focused tests for your change first. For the subtitle editor, run
`pnpm exec playwright test --config tests/playwright.project-movies.config.cjs`.
The patcher source bundles pin `package.json`, including its test scripts.
Recheck the source bundles if you change that file.

For release acceptance, run the broader platform and browser matrix.
Use this command to discover the Python unittest suite.

```sh
uv run --locked python -m unittest discover -s tests -p 'test_*.py'
```

Provider tests should mock transport and never incur real charges. Game tests
must distinguish public synthetic fixtures, private authorized local analysis
and actual runtime checks. Never package the development environment wholesale.

### Choose a focused check

Run these from the prepared source checkout. Keep the [tutorial test instances](plugin-tutorial.md#prepare-a-separate-development-installation) separate from your normal data.

| Change | First check | Also verify |
| --- | --- | --- |
| Python provider or format | `uv run --locked python -m unittest discover -s tests -p test_new_author.py` | Round trip an empty translation and a Unicode edit. |
| Browser extension | `node --test tests/test_plugin_sdk.cjs` | Check the type declarations, permissions, disposal and a failed request. |
| Workbench action or host service | `uv run --locked python -m unittest discover -s tests -p test_sdk_services.py` | Verify what an ordinary project member can do. |
| Native engine or edition pattern | `uv run --locked --extra game-assets python -m unittest discover -s tests -p test_new_plugin_starter.py` | Check a missing provider and the original source fingerprint. |
| Bundled game discovery | `uv run --locked --extra game-assets python -m unittest discover -s tests -p test_folder_discovery.py` | Verify the [generated index](game-plugins.md#make-a-bundled-edition-discoverable) and an explicitly disabled dependency. |
| HTTP route or schema | `uv run --locked python tools/check_http_surface.py` | Check invalid bodies and permissions using the service's own tests. |

## Documentation maintenance

Ask someone unfamiliar with the feature to complete the task from the guide alone. Stop at each screenshot. Can they identify the next control and tell whether it worked? For chat, show a sent message and a reply. For a patch, show the finished download and the installer step on the receiving side. Use synthetic data.

In `illustrated/shots.json`, match `chapter` to the filename, `section` to its heading ID and optional `afterText` to a unique phrase in the rendered instruction. Inspect placement on a small screen, enlarge the image and test the next link. Confirm the final state independently, for example by reopening the saved entry.

Begin each English guide with the task and prerequisites. Group the steps, limits and recovery advice by goal.
Register pages in [navigation.json](../navigation.json). Use relative Markdown
links and standard headings for the generated HTML/search/sidebar navigation.
Only user-facing guides belong in [navigation.user.json](../navigation.user.json).
No framework-specific macros or copied external artwork.

Use a separate environment for the documentation renderer. In PowerShell,
run the following from the complete source checkout. On Linux, replace
`.docs-builder/Scripts/python` with `.docs-builder/bin/python`.

```powershell
python -m venv .docs-builder
.docs-builder/Scripts/python -m pip install --require-hashes -r tools/manual-site/requirements.txt
.docs-builder/Scripts/python tools/build_manual_site.py
.docs-builder/Scripts/python tools/build_manual_site.py --check
.docs-builder/Scripts/python tools/build_manual_site.py --profile user
.docs-builder/Scripts/python tools/build_manual_site.py --profile user --check
```

Alternatively, to build and check just the complete illustrated website, use these commands in the same environment.

```powershell
.docs-builder/Scripts/python -B illustrated/build.py
.docs-builder/Scripts/python -B illustrated/build.py --check
```

The full illustrated website lives in `docs/site/`. The user edition is generated in `docs/user-site/` and travels in the offline package under `system/app/docs/site/`. The full edition includes the developer chapters, API contracts and linked code examples. The user edition only includes chapters selected in the user navigation.

In an extracted documentation source kit, use `--source-bundle` with `tools/build_manual_site.py`. The illustrated builder detects the source kit automatically. Rebuild the user edition from a complete checkout.

### Add a screenshot

1. Reproduce the task with a clean demonstration project and an English interface. Use synthetic content and hide credentials, private links, personal data and machine-specific paths.
2. Save the PNG in `illustrated/screens/`. Give it a unique lowercase identifier using letters, digits and hyphens. The filename should be that identifier followed by `.png`.
3. Add a record to `illustrated/shots.json` in reading order. Use the filename stem for `id`, the Markdown page stem for `chapter` and the generated heading ID for `section`. Write a short `title` and a `note` explaining what the reader should verify.
4. If you add numbered `points`, use pixel coordinates inside the original PNG and explain them in the caption. Recheck them when the image changes.
5. Rebuild both profiles. Open the guide at desktop and phone widths, then verify the enlarged screenshot, keyboard navigation and the link back to its section.

Edit `docs/en/development/sdk-reference.md` alongside the Python exports and browser
declarations. The site builder renders this Markdown without regenerating
signatures from code.

### Check the published pages

After rebuilding the full site from a complete checkout, serve just the
generated directory on the local machine.

```sh
python -m http.server 20599 --bind 127.0.0.1 --directory docs/site
```

Open a second terminal in the source root and run the browser checks.

```sh
pnpm exec playwright test --config tests/playwright.manual-site.config.cjs
```

The checks cover the hosted and offline guides, mobile navigation, search,
the **Download** destination and the SDK version in the published guides.
If the SDK version check fails, compare `src/scriptneko/sdk/contracts.py`,
`static/plugin-host.js` and `docs/plugin-sdk.d.ts`. Check the API changes
before updating the reference. Keep each example's `min_sdk` at the
earliest version that supports its features. Rebuild and run the checks
again. Press Ctrl+C in the first terminal to stop the local server.

### Publication contents

The full website contains current developer guides. Keep the local build manifest and the reproducible source kit outside the public directory. The user edition contains selected usage guides, exact notices and
deployment examples. HTML publication excludes development logs, change records
and obsolete API instructions.

`tools/check_manual.py` verifies navigation/local links and can create a private
file-level source coverage inventory. `tools/license_audit.py` records licensing
evidence separately. Neither scanner proves every line was manually reviewed,
nor replaces functional tests or rights clearance.

