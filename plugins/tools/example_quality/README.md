# Tag checking — Complete API 2 example

Disabled by default, this plugin demonstrates translator/editor panels, project action `inspect` and hook `editor.before_save`. It makes no network calls and has no extra dependencies.

Enable in **Global Settings → Plugins**. `enforce_tags` blocks an individual dialogue write if the multiset of [] or {} tags (including repetitions) differs from the original. Host EditService writers share this hook, including supported import and batch edit paths. It does not intercept arbitrary direct database writes. This is an example rule, not a complete game-format parser.

`panel.js` uses the public host SDK; the action requires project access. Text analysis writes no changes. Disabling requires refreshing open pages to remove an already-mounted panel. Code changes require server restart. Code runs with application permissions, without a sandbox.

Implementation and AI instructions: [docs/PLUGINS.md](../../../docs/PLUGINS.md). Tests: `python tests/test_plugins.py` and `python tests/test_plugin_app.py`.
