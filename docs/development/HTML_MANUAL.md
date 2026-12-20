# Build the HTML handbook

The English Markdown under `docs/en/` is the content source. Its
`navigation.json` controls the full developer book; `navigation.user.json`
selects the end-user pages. `tools/build_manual_site.py` defaults to the full
profile in `docs/site/`; edit Markdown or `tools/manual-site/`, then rebuild.
Only the selected current guides become HTML pages. Edit their Markdown sources
rather than patching generated HTML. Run
`python tools/check_manual.py --all-docs` to check local links and heading anchors
across the handbook, technical guides and first-party READMEs before rebuilding.

## User-package profile

`python tools/build_manual_site.py --profile user` writes the selected user
handbook to `docs/user-site/`; append `--check` for a read-only byte check.
This profile omits developer pages, technical source downloads, the documentation
source download and build inventory links. `tools/user_distribution.py` maps
these outputs into installed `docs/site/`, omitting the generated `build.json`.
The two exact asset-provenance documents required by the standalone patcher
remain installed under `docs/licenses/`. Raw Markdown, type contracts, reports,
tests and the full developer book stay in `system/app/ScriptNeko-source.zip`,
alongside the complete source/build closure. The source-download instructions
below describe the full profile.

## Build tools

The generator uses **Mistune 3.4.0**, pinned with wheel/source hashes in
`tools/manual-site/requirements.txt`. This BSD-3-Clause renderer is a development
tool. It is not added to the application runtime, `pyproject.toml` or `uv.lock`.
The exact license and provenance are beside the requirements file.

Use a separate build environment. For example, with the normal developer Python
and uv installation on Windows:

```powershell
uv venv .artifacts/docs-builder --python 3.14.8
uv pip install --python .artifacts/docs-builder/Scripts/python.exe --require-hashes -r tools/manual-site/requirements.txt
.artifacts/docs-builder/Scripts/python.exe tools/build_manual_site.py
.artifacts/docs-builder/Scripts/python.exe tools/build_manual_site.py --check
.artifacts/docs-builder/Scripts/python.exe -m unittest tests.test_manual_site
```

On Linux, use `.artifacts/docs-builder/bin/python`. No dependency installation is
performed by the generator or ordinary application startup. A missing or different
renderer version causes a clear build error.

## Read and preview

Open `docs/site/index.html` directly. Navigation, search, code copying and theme
controls work without fetching a JSON index or loading a CDN. Theme persistence
uses local browser storage when available; storage restrictions do not prevent
reading or changing the current page's theme.

For HTTP preview, serve only the generated directory:

```sh
python -m http.server 20599 --bind 127.0.0.1 --directory docs/site
```

Open `http://127.0.0.1:20599/`. Stop that server after preview. This is a static
reading copy, not the application server. For eventual static hosting, publish the
contents of `docs/site/`; the generator does not register or deploy a website.

With the repository's existing browser development dependencies installed:

```sh
pnpm exec playwright test --config tests/playwright.manual-site.config.cjs
```

The focused browser suite expects the HTTP preview above and also opens the same
files through `file://`. It saves desktop/mobile light/dark screenshots privately.

## Preferred source download

Every generated page in the full profile links to `downloads/manual-source.zip`. This deterministic
archive contains the selected current guide Markdown/navigation, generator/helper,
original template/assets/notices, deployment examples and exact editable bytes of
linked technical source downloads. Unselected documentation and historical records
are excluded. It contains no generated site, nested output ZIP, private installation
data or application binaries.

After extracting it, follow `MANUAL_SOURCE_README.md` and build with
`tools/build_manual_site.py --source-bundle`. `MANUAL_SOURCE.json` supplies the
exact current publication inputs, so both guide profiles can be rebuilt
without the complete application repository. Existing text remains editable;
new builds record fresh hashes. The archive uses fixed timestamps/modes and stored
ZIP entries for byte-identical Windows/Linux output. `--check` also checks this ZIP.

## Output and safety

- Manual Markdown links become relative HTML links. Heading IDs, navigation,
  previous/next pages and search use the same generated page inventory.
- Both profiles publish only their navigation-selected current guides as HTML.
  Non-guide Markdown, documentation records and directory references fail the build.
- Full-profile links to current code, schemas and type files become exact UTF-8
  downloads under `downloads/source/`. HTML/SVG source receives an additional
  `.txt` suffix and a download link. It never becomes a rendered documentation page.
  Download links cannot use document anchors. Binary and oversized sources fail.
- Exact allowlisted license notices and deployment examples are available in both
  profiles. Original code, native names and localized test/data values retain their
  bytes in downloads; the current guide prose is English.
- Local references must belong to the release source allowlist. Private databases,
  installation settings, caches, secrets and paths outside the repository are denied.
- Raw Markdown HTML is escaped. Active/encoded URL schemes and remote images are
  rejected. Generated JSON is safe inside its inert script element. Search renders
  text through DOM APIs, with no `innerHTML`, `eval` or network calls.
- Every generated local link, anchor and asset is checked. `build.json` records
  content hashes; build metadata has no generation timestamp or machine-specific
  absolute path. Technical downloads retain their original bytes.
- `--check` compares generated bytes without writing. Rebuilds replace only the
  recognized generator's tracked files and refuse unmanaged output or extra files.

The HTML theme uses ScriptNeko plum colors, the local brand logo, native system
fonts and light/dark palettes. The ordinary book navigation remains usable
without JavaScript. Search, theme controls, copy buttons and the mobile drawer
progressively enhance it.
