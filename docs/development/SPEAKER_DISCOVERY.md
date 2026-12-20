# Read-only source speaker discovery

[OpenAPI contract](../../schemas/speaker-discovery.openapi.json)

`POST /api/v1/projects/{project_id}/speaker-discovery` reads actual dialogue
files after the wizard's format selection. It also supports draft projects
whose format assignments have not yet been saved. It requires a current
administrator session, CSRF and the allowed origin. The request accepts no
filesystem directory, arbitrary recipe body, actor identity or query parameter.

```javascript
const inventory = await projectApi('/speaker-discovery', 'POST', {
  recipe_names: selectedRecipeNames,
  expected_revision: configuration.revision
});
```

The saved recipes use the same format registry and explicit recipe-selection
policy as document imports. Several matching recipes produce a per-file
`ambiguous_recipe` error and the matching names; they are never resolved by
assignment priority. Files which fail to parse do not contribute partial
speaker or dialogue counts. Metadata and generated output directories are
excluded by the shared project-source catalogue.

The response contains `configuration_revision`, `source_revision`, selected
`recipe_names`, `speakers`, `files` and `summary`. Every speaker has its exact
untrimmed source label, stable SHA-256 `id`, dialogue `count`, `file_count`, and
up to three source excerpts of 180 characters. An explicit empty string is
a separate narration record. Missing/null speakers only contribute to
`summary.unknown_speaker_dialogues`; the client must not assign them to the
narrator or infer their identity from dialogue text.

The source revision binds project identity, ordered recipes including their
current configuration, source filenames and SHA-256 hashes of the actual source
bytes. Source inventory, file metadata, recipes, administrator authority and
configuration revision are rechecked before returning the result. The endpoint
does not write project configuration, documents, import plans, dialogue entries,
history, translation memory or images, and it never calls VNDB or an AI provider.

Before leaving a reviewed mapping stage, revalidate the same source snapshot:

```javascript
await projectApi('/speaker-discovery', 'POST', {
  recipe_names: inventory.recipe_names,
  expected_revision: currentConfiguration.revision,
  expected_source_revision: inventory.source_revision
});
```

Any source/recipe change returns 409 `conflict`; refresh the inventory and show
the mappings for another review. Character mapping changes are saved separately
through the canonical conditional project configuration update, using character
`speakers` arrays. This discovery endpoint does not authorize or persist them.
Its revalidation checks the instant of the response, not a lock on subsequent
filesystem changes. Actual imports still bind and check source hashes through
their own import-plan/apply transaction.

Limits match project archive and format boundaries: 5000 files, 64 MiB per
file, 512 MiB total source bytes, 100000 dialogues per document, 1000000 total
dialogues, 10000 distinct labels and a 2 MiB response. Source labels must fit
the canonical character binding limit of 512 Unicode characters. Oversized
requests are rejected above 256 KiB. Two concurrent discovery slots are
available per application; another request returns 503 for a safe retry.
