# Project enrichment and canonical characters

The host services implement [ADR 0054](../adr/0054-canonical-characters-and-reviewed-enrichment.md).
External catalogue plugins use the public SDK, not these internal module paths.
Data is committed to the core database and works without the originating plugin.

Wizard extensions can declare the SDK 2.18 dashboard slot `wizard.enrichment`.
It contributes an optional step after Glossary. The host saves local context
before entering it and defers the plugin's `host.wizard.onReady` callback until
the user continues past that step. Restoring an earlier wizard step does not
apply prepared catalogue data. See the browser lifecycle and minimum SDK rules
in [Plugin SDK](PLUGIN_SDK.md#character-and-wizard-panels--browser-sdk).

## Image previews through the public SDK

SDK 2.4 exposes `host.enrichment.image_thumbnail(data, profile='portrait')`.
Declare `min_sdk: "2.4.0"` and the `enrichment.prepare` service. The input is
original image `bytes` (1 byte–5 MiB), with profile `portrait` (256 px) or
`cover` (640 px). The typed result `ImageThumbnail` contains `data: bytes`,
`mime: "image/webp"`, and `sha256` of the thumbnail bytes. Import both
`ImageThumbnail` and `ThumbnailProfile` from `scriptneko.sdk` when annotating
helpers. This is a UI representation, not replacement import data.

```python
import base64
from scriptneko.sdk import ImageThumbnail

def image_preview(original: bytes, host) -> dict:
    thumbnail: ImageThumbnail = host.enrichment.image_thumbnail(original, 'cover')
    return {
        'mime': thumbnail['mime'],
        'sha256': thumbnail['sha256'],
        'data': base64.b64encode(thumbnail['data']).decode('ascii'),
    }
```

Call only inside an administrator's plugin action. The service checks the
declared grant, cancellation and current active administrator before and after
processing. A supplied project scope must identify a current project; global
new-project previews work without a project ID. Background hooks and readonly
callbacks cannot call it. Full decode budgets, EXIF orientation, alpha,
no-upscaling and the durable bounded cache are owned by the host; plugins must
not import internal adapters or duplicate that pipeline. Keep original cached
bytes, MIME and SHA-256 in the import proposal and source provenance. Preview
encoding needs no additional source/network request. See
[image derivatives](IMAGE_DERIVATIVES.md).

## Character contract

Every configuration character contains exactly:

```json
{
  "id": "0123456789abcdef0123456789abcdef",
  "name": "Alice",
  "gender": "F",
  "desc": "Approved context",
  "aliases": ["Al"],
  "speakers": ["Alice", "アリス"],
  "external_refs": [{"namespace": "catalogue", "id": "person-1"}]
}
```

ID: 32 lowercase hex characters. `gender` is an approved M/F/N grammatical
translation hint, not a claim about an external source's biological sex.
An empty display name is allowed to preserve narrator rows. Exact speaker
mapping may include the empty narrator string. A speaker can belong to only one
character; aliases do not assign speakers implicitly. External references are
unique across the project. Aliases/speakers have at most 1000 entries of 512
characters; aliases are nonempty. References have at most 100 entries, namespace
`[a-z][a-z0-9_-]{0,63}` and a nonempty ID of up to 256 characters. The character
aggregate has at most 10000 rows/4 MiB UTF-8.

`GET /api/v1/projects/{project_id}/characters` returns canonical characters with
their `portrait` descriptor, plus a revision. The configuration resource remains
the canonical character-edit command; the portrait list does not create a
parallel character-write API. The source-speaker list returns exact names,
stable name IDs, `character_id`, `has_avatar` and the mapped portrait descriptor.

## Selected source proposal

The source-neutral host proposal contains `source`, `characters` and optional
`story_context`, `glossary`, `cover`, `portraits`, `replace`.

`source` has exactly `namespace`, `id`, `url`, `label`, `license`,
`snapshot_sha256`. Source URL is HTTPS. Character proposals contain exactly
`source_id`, `target_id` (local ID or null), `name`, `gender`, `desc`, `aliases`,
`speakers`. Speaker mappings must refer to speakers actually present in the
project. An external identity determines an existing character or a deterministic
new ID; an explicit target cannot steal another character's external reference.
Optional `selected_fields` explicitly limits changes to name/gender/desc/aliases/
speakers. Without it all fields are selected. Unselected fields preserve previous
approved imports; unchecked UI options must use this selection, not empty strings
that could otherwise represent an intentional source change.

Glossary proposals have `term`, `translation`, `notes`; the host preserves IDs.
Cover has `data` (bytes) and `source_url`. Portraits additionally have `source_id`
belonging to a selected character. Transport adapters pass bytes internally;
images are never unvalidated arbitrary HTML or dynamic plugin asset paths.

Explicit replacements use `cover`, `story_context`,
`character:<source_id>:<field>` (name/gender/desc/aliases/speakers/portrait) or
`glossary:<term>`. Defaults fill unowned empty fields. A subsequent source refresh
updates unchanged imported fields; local edits, including emptying a field or
deleting an image, are preserved. Conflicts appear in the preview. Explicit
replacement is the only way to overwrite a reviewed local value.

Aliases and speaker mappings are ordered sets with explicit contribution
ownership. Their provenance stores `source_values` (the selected source list),
`owned_values` (entries contributed by that source), and `approved_values` (the
complete approved list after merging). The first mapping of an existing character
keeps its local entries without claiming them, even when they also appear in the
source. A refresh removes only that source's unchanged contribution; entries
owned by another source remain until that source withdraws them as well. Changing,
reordering or clearing an approved list locally produces a preview conflict and
preserves the complete local list. Explicit replacement replaces the complete
list and assigns the incoming entries to the selected source. Source data and
approved merged data must never be stored as one baseline.

## Preview and application

Preparation returns `preview_id`, `project_id`, `expires_at`, `changes`,
`conflicts`, final `characters` and the selected `source`. It does not change the
project. The preview binds actor, plugin, project, source snapshot, selected
fields, staged image hashes and current core revisions.

The context clock advances for metadata changes and every committed source
provenance update. An import that changes only ownership, source metadata or
baselines therefore invalidates all older previews. The clock is monotonic even
when core values and source records return to an earlier value; timestamps and
content hashes alone are not concurrency guards.

Application accepts that preview ID and stable `operation_id` (16–128
alphanumeric/underscore/hyphen characters). The current administrator and
project are checked inside the write transaction. A stale/expired preview gives
409 and requires a new review. Cross-actor/project/plugin preview use fails.
Success returns the project enrichment snapshot, applied changes and operation
ID. Repeating the exact operation returns its durable result even after later
changes; using an operation ID for another preview gives `operation_conflict`.

Context, glossary, cover, portraits, provenance and receipt share one transaction.
A failure publishes none of them. Temporary asset cleanup cannot destroy a
successful receipt. Network, provider calls and decoding never occur in apply.

Read snapshot: `project_id`, `revision`, `configuration_revision`, `characters`, `story_context`, `speakers`,
full `glossary` response, cover response and `provenance`. Provenance includes
source links/license/snapshot hash, last-import baselines and image origin URLs.
It is core data, not a second plugin-owned character store.

`configuration_revision` is the exact canonical configuration CAS hash for the
requesting actor, distinct from the enrichment resource's `revision`. Forward
the unmodified receipt to `host.enrichmentApplied(snapshot)`. Historical operation
replays retain their original hash; if the current configuration is newer, the
wizard preserves local fields and asks for an explicit configuration reload.
