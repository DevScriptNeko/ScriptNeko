# GitHub and documentation publication

This repository contains the ScriptNeko application source and the generated
user guide. `docs/en/` and `illustrated/` are editable guide inputs;
`docs/user-site/` is the generated offline manual and the static asset directory
for the existing `scriptneko-docs` Cloudflare Worker. `docs/site/` is the separate
full developer guide. Publishing source to GitHub alone does not deploy the site.

## Verify before a public push

Use the source allowlist in `source-manifest.json` and
`tools/source_snapshot.py list` to review the selected files. Maintainers also
keep a fresh `PUBLICATION_MANIFEST.json` and a prepublication report with exact
hashes, candidate-only changes and remaining gates; these review artifacts are
local handoff files and are intentionally not committed to this repository.
The generated user guide
has two control files: `build.json` and `.assetsignore`. The latter excludes
both from Cloudflare's public assets. `docs/public-site-hashes.json` pins the
236 files expected from this candidate; the read-only documentation workflow
rebuilds them and checks every byte. The current live site predates the Crunch
support note and differs in 34 public files. These expected hashes describe a
future deployment, not current live parity. Source, license texts and notices travel
with the application; game files, personal projects, secrets and caches do not.
The owner's later GPL-3.0 publication confirmation for Sakura and loading
artwork is recorded in [the asset attestation](../licenses/ASSET_PUBLICATION_ATTESTATION.md)
without changing the hash-pinned patcher source register.

## Connect the existing Worker after publication review

In Cloudflare Workers & Pages, open the existing `scriptneko-docs` Worker,
then **Settings → Builds → Connect** to the GitHub repository
`DevScriptNeko/ScriptNeko`. Use the intended production branch (`main` if that
is the chosen default) and repository root `./`. Configure:

```text
Build command:
python3 -m pip install --require-hashes -r tools/manual-site/requirements.txt && python3 -B tools/build_manual_site.py --profile user --output .site-build && python3 -B tools/verify_public_docs.py .site-build docs/user-site docs/public-site-hashes.json

Deploy command:
npx wrangler deploy
```

The Worker name must match `wrangler.jsonc`; that file points at
`./docs/user-site`. The repository does not contain a Cloudflare API token,
account ID or DNS route. Keep deployment credentials in Cloudflare's Build
settings. Connecting the repository causes future production-branch pushes to
build and deploy this Worker, so connect it only after the release is approved.
The existing domain routing remains managed in Cloudflare.

Cloudflare documents [connecting an existing Worker to Git](https://developers.cloudflare.com/workers/ci-cd/builds/),
[Build settings and the optional build command](https://developers.cloudflare.com/workers/ci-cd/builds/configuration/),
and [`.assetsignore` for static assets](https://developers.cloudflare.com/workers/static-assets/binding/#ignoring-assets).
