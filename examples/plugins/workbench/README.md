# SDK Workbench

A working example of an offline provider, validator, JS panel, format and document,
queue and per-project-state services. It does not pretend to translate:
the provider adds an explicit `DEMO:` prefix. Disabled by default.

1. Copy the whole directory to `plugins/workbench` in your own test installation.
2. Run `python tools/check_plugins.py --root plugins --load` in the project environment.
3. Restart the test instance and enable Workbench in plugin settings.
4. Import `recipe.json` through public Recipes/v1 using an authenticated administrator
   session, following the [author walkthrough](../../../docs/development/AUTHOR_WALKTHROUGH.md),
   and select the project recipe. Do not copy a plain recipe into migrated `game_templates/`;
   the API creates the storage record and receipt.
   Example `.nekojson` input:
   `{"dialogues":[{"key":"a","source":"Hello","target":""}],"metadata":{"keep":true}}`.
5. Import the file, open editor/translator and use the SDK Workbench panel.
   The provider also appears in Live Test and editor AI.

`save` demonstrates writes with expected_revision and operation_id. Do not invoke it without
a deliberate user action. `preferences` counts calls separately per project.
Settings migration accepts old `old_prefix`; data migration initializes `visits`.
State is a JSON object up to 1 MiB. Owned sources import only `scriptneko.sdk`.
`test_sdk_services.py` installs the external example and runs flows
without host changes, provider accounts or a production server.
