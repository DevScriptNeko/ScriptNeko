# Phrasebook: Minimal provider and format

A new-author example using only standard Python and
`scriptneko.sdk`. No networking, secrets, host services, private imports or SQL.
The provider handles only `Hello` → `Cześć` and `Goodbye` → `Do widzenia`
for en → pl. Other text/languages produce explicit errors; this demonstrates a contract.

1. Copy the whole folder to `plugins/phrasebook` in your own test installation.
2. Use its interpreter to run `python plugins/phrasebook/selftest.py`.
3. Check manifests: `python tools/check_plugins.py --root plugins --load`.
4. Restart the test server and enable Phrasebook in Global Settings → Plugins.
5. Import `recipe.json` through public Recipes/v1 using an authenticated administrator
   session, following the [author walkthrough](../../../docs/development/AUTHOR_WALKTHROUGH.md).
   Do not copy the plain definition directly into a migrated `game_templates/` store:
   the API creates its revisioned record and receipt. Create an en → pl project and select
   the Phrasebook provider and Phrasebook messages recipe.
6. Upload `a.phrasebook`:

```json
{"messages":{"greeting":{"source":"Hello","speaker":"A"}},"metadata":[42]}
```

Import, translate, edit and export. The format preserves keys,
source, unknown fields and deliberately empty targets. An empty projection preserves original
bytes; duplicate JSON keys and invalid structure are rejected. The format does not
open files: input and atomic publication belong to the host.

Extension code remains in `plugin.py`; `selftest.py` is an author test,
not an entrypoint. Disabling the plugin blocks provider and format alike.
Do not use it as a general translator in production projects.
