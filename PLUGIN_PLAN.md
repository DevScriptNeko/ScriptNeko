# Shared plugin system — historical implementation plan

**Historical record, 9 September 2026.** This document preserves the original
API 1 rollout, not the current extension contract. New authors use
[API 2 / SDK 2.21](docs/PLUGINS.md), the [public SDK](docs/development/PLUGIN_SDK.md)
and the [installation/catalog contract](docs/development/PLUGIN_DISTRIBUTION.md).
The original Polish record is preserved in the maintainer audit archive.

## Original scope

1. Discover local JSON manifests with unique IDs, API versions, controlled
   loading, explicit activation and isolated extension failures.
2. Share a provider-neutral translation request/response; keep project context
   in the host and model/transport in the provider, without silent fallback.
3. Move DeepSeek, Gemini and OpenAI transport/configuration into plugins while
   migrating existing settings deliberately.
4. Connect file translation, translation tests and editor AI to one registry.
5. Expose translation/save hooks, project actions, declared UI assets and a
   public browser SDK; enforce authorization in the host.
6. Provide administrator activation/settings without returning stored secrets.
7. Supply author documentation and a complete example.
8. Test manifests, response validation, configuration, migration, authorization,
   UI and syntax offline, without paid model calls.

## Recorded result and limits

The 9 September record reports completion of these eight items, with 12 registry
and API tests, 10 provider tests and six application integration tests passing.
It also reports template/syntax checks and a 390 px settings preview. These are
historical results; this document does not claim a new test run or current
production-server inspection.

At that checkpoint the shared code still used `plugin_api.py` and the save hook
covered only an individual editor save. Those descriptions are superseded:
`plugin_api` was removed, current imports use `scriptneko.sdk`, and current
EditService writers share the documented hooks. API 1 is rejected. ZIP/catalog
installation now exists as an explicit install-disabled workflow; it does not
run pip or activate downloaded code automatically.

Python plugins retain process privileges and JavaScript retains same-origin
page privileges. They require administrator trust and are not sandboxed. Code
or manifest changes require restart; disabling rejects new calls while already
admitted calls may finish. Model availability and external billing remain
provider-dependent. Use current contracts and fresh acceptance evidence for a
new release.
