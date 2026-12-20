# Public SDK reference

[Plugin author guide](plugin-sdk.md) · [Normal plugin tutorial](plugin-tutorial.md) · [Game plugin tutorial](game-plugin-tutorial.md) · [Browser plugin guide](browser-sdk.md)

This reference documents the current **plugin API 2 / SDK 2.27.0** public surface.
Import the exported Python contracts from `scriptneko.sdk`. The local-device
client and offline harness have their own public modules, shown below. Callbacks
are synchronous unless a browser signature explicitly returns `Promise`.

The Python signatures below preserve the source annotations and keyword-only
parameters. A field marked `NotRequired` may be omitted from a TypedDict. A
type union is written as `or` in field tables and as `|` in Python signatures. A
dataclass field using `field(...)` follows the displayed factory/init options;
it is not a mutable shared default. Frozen values are host snapshots, so create
a replacement value instead of changing them in place.

## Find the contract for a task

Start with the smallest example that handles your input. Use the reference below to check exact signatures, optional fields and failure behavior before extending it.

| Task | Read first | Example or related contract |
| --- | --- | --- |
| Register a provider, action or hook | [Registration and lifecycle](#registration-and-lifecycle) | [Plugin author guide](plugin-sdk.md#capability-contracts) |
| Implement model calls or image generation | [Provider requests and image envelopes](#provider-requests-results-and-image-envelopes) | [Input and output bounds](#input-and-output-bounds) |
| Read or update project data | [Service permissions](#service-authorization-and-result-shapes) | [Invocation and host services](#invocation-and-scoped-host-services) |
| Prepare project information for review | [Enrichment values](#enrichment-proposal-values) | [Wizard integration](browser-sdk.md#wizard-and-enrichment-slots) |
| Move plugin data between installations | [Portable project content](#portable-project-content) | [Manifest types](#manifest-types) |
| Preserve text and metadata during export | [Document formats and JSON spans](#document-format-and-json-span-contracts) | [Phrasebook exercise](plugin-tutorial.md) |
| Build a game profile | [Game packages](#game-asset-and-package-contracts) | [Synthetic game exercise](game-plugin-tutorial.md) |
| Decode or write native images | [Native images and raster helpers](#native-image-contracts-and-raster-helpers) | [SDK 2.27.0 codec helpers](#native-codec-helpers) |
| Create a browser panel | [Browser plugin API](#browser-plugin-api) | [Workbench exercise](browser-sdk.md) |
| Test a callback without starting a server | [Offline harness](#offline-author-harness) | [Errors and uncertain outcomes](#errors-and-uncertain-outcomes) |

## Authoring rules

- `setup(context)` registers declarations. Start external resources in `on_start`
  or lazily in an admitted callback; clean them up in `on_shutdown`.
- Namespaced format/codec/profile IDs use `plugin_id:name`. Declare every
  capability, service, action, UI surface and dependency in `plugin.json`.
- Use `context.host` only for its current invocation. A `project_id=None`
  invocation does not grant project access. The host rechecks capabilities,
  project permissions, read-only state, revisions and locks at service boundaries.
- A write uses the caller's expected revision and one stable operation ID for
  the exact command. A timeout or cancellation does not prove that a server or
  external provider did not apply work. Reconcile the receipt before retrying.
- Public error text must omit credentials, private paths and raw provider
  headers. Trusted plugin Python is executable code; service envelopes are not
  an operating-system sandbox.

## Service authorization and result shapes

| Host member | Manifest service | Result / write contract |
| --- | --- | --- |
| `documents.list`, `documents.entries` | `documents.read` | Bounded canonical project snapshots |
| `documents.apply` | `documents.write` | Expected revisions and durable operation receipt |
| `jobs.list`, `jobs.get` | `jobs.read` | Visible current-project job snapshots |
| `jobs.control` | `jobs.control` | Host-owned control action and receipt |
| `storage.read`, `storage.update` | `storage` | Plugin/project or installation JSON namespace |
| `formats.parse`, `formats.render` | `formats` | Pure bytes-to-Document / Document-to-bytes transforms |
| `enrichment.read` | `project.read` | Canonical project metadata snapshot |
| `enrichment.image_thumbnail`, `enrichment.preview` | `enrichment.prepare` | Bounded UI bytes / saved validated proposal |
| `enrichment.apply` | `enrichment.apply` | Reauthorized application of a saved preview |

Service methods annotated `dict` intentionally return host-owned JSON snapshots
or receipts. Consume the named current contract of the relevant operation, not
private database columns. A service rejection is a safe `PluginError`; check its
`code`, `retryable` and `uncertain` fields. The [HTTP contract index](../reference/api.md)
links the complete schema for operations that cross the browser boundary.

The document entry projection exposes `id`, `project_id`, `document_id`,
`file_key`, `unit_id`, `source_text`, `target_text`, `speaker`, `entry_status`,
`revision`, `is_locked` and `lock_note` where present. Document-list responses are
`{items, total, limit, offset}`; entry-list responses are `{items, limit, offset}`.
No private persistence/location columns are exposed. Document, job-control and
enrichment writes require an active writable action invocation. Storage updates
may also run in a writable observer invocation; read-only callbacks cannot write.

## Input and output bounds

| Value | Current envelope |
| --- | --- |
| ProviderImage | PNG/JPEG, 1 byte to 128 KiB; each edge 1–1024; at most 1,048,576 pixels; matching SHA-256 |
| TranslationRequest | At most 10 ProviderImage values; max_output_tokens is positive int or None |
| ImageInputCapability | max_images 1–10; max_bytes ≤128 KiB; max_edge ≤1024; input_token_bound ≤65,536; all positive integers |
| EditableImage | PNG/JPEG, 1 byte to 32 MiB; edges 1–8192; at most 16,000,000 pixels; matching SHA-256 |
| ImageEditCapability | Positive bounds up to 32 MiB / 8192 edge / 16,000,000 pixels / 1,000,000 input and output tokens |
| ImageEditRequest | Nonblank prompt ≤32,000 chars and 64,000 UTF-8 bytes; nonempty model ≤200 chars; canonical project/batch IDs; positive actor ID; timeout 1–600 seconds |
| ImageEditResponse | EditableImage and integer token count 0 ≤ tokens <2^53 |
| Format Document | At most 100,000 unique keyed units; each source/target ≤1,000,000 chars; document byte budget 64 MiB |
| ArchiveIndex | At most 100,000 members; each member ≤256 MiB; aggregate expanded bytes ≤16 GiB; no duplicate/case-colliding names |
| ImageFrame | Bounded PNG ≤32 MiB; matching edges 1–8192 and ≤16,000,000 pixels |
| ImageDocument | Native raw bytes ≤128 MiB; 1–4096 frames; aggregate PNG views ≤256 MiB and ≤128,000,000 pixels |
| GameProfile | 1–8192 physical native inputs total; current JSON metadata ≤16 MiB; exact codec version/configuration pins |
| Portable extension | Genuine finite JSON object, ≤1 MiB encoded and nesting ≤40; no credentials/settings/executable content |
| Offline native fixture | Input, replacement and expanded native package byte fixture budgets ≤64 MiB |

Limits are admission boundaries, not permission to fetch data or overwrite native
files. A codec must also validate its own exact format variant and preserve all
unselected native content. Validate provider/edit envelopes before dispatch and
report usage truthfully after dispatch.


## Registration and lifecycle

[Trace a working setup function](plugin-tutorial.md#understand-the-files-and-registration) · [Back to task finder](#find-the-contract-for-a-task)

### API_VERSION

```python
API_VERSION = 2
```

### SDK_VERSION

```python
SDK_VERSION = '2.27.0'
```

### Native codec helpers

Import these names from `scriptneko.sdk` and declare `min_sdk: "2.27.0"`.

| Helper | Contract |
| --- | --- |
| `check_cancellation()` | Check the current invocation for cancellation. Outside an invocation this returns immediately. |
| `JsonFormat` | Built-in JSON document adapter for codecs that specialize its parsing or rendering. |
| `MAX_IMAGE_BYTES`, `MAX_IMAGE_PIXELS`, `MAX_IMAGE_FRAMES`, `MAX_DOCUMENT_PIXELS` | Host limits on image size, individual frames and aggregate pixels. |
| `TILE_EDGE`, `PNG_SIGNATURE`, `ImageOutputBuffer(limit)` | Raster tile size, PNG header bytes and a byte buffer that rejects writes past the specified limit. |
| `parse_png_chunks(raw, *, atlas=False)` | Validate PNG framing and return width, height, color type, chunk records and trailing bytes. Use `decode_png_rgba` for pixels. |
| `decode_dib24_icon(raw, width)`, `encode_dib24_icon(raw, width, rgba)` | Read or edit an uncompressed square 24-bit icon DIB. Preserve the mask and edit opaque pixels only. |
| `decode_nightshade_shifted(raw)`, `encode_nightshade_shifted(text)` | Convert between the Nightshade Polish CP932 variant and Unicode at complete character boundaries. |
| `DELTA_BLOCK_BYTES`, `MAX_SHORT_DELTA_BYTES`, `stock_delta_geometry(before, after)` | Query stock patch size limits. For long resources, the geometry helper returns `edge`, `midblock`, `balanced` or `None`. The host verifies the actual content before encoding. |

### PluginContext

Registration is staged: a failing setup never leaves half-registered hooks.

#### PluginContext.__init__

```python
__init__(self, plugin_id: str, data_dir=None, *, host=None)
```

The host creates this context for setup. plugin_id is the manifest identity; host is the invocation-scoped HostServices facade; data_dir is optional plugin-owned persistent storage. The constructor performs no resource startup.

#### PluginContext.register_challenge

```python
register_challenge(self, render: Callable[[Settings], str], verify: Callable[[str, str, Settings], bool]) -> None
```

Register one synchronous render(settings) -> str and verify(challenge, answer, settings) -> bool pair for an auth_challenge plugin. Returns None; duplicate registration is rejected.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.on_shutdown

```python
on_shutdown(self, callback: Callable[[], None]) -> None
```

Register one synchronous zero-argument cleanup callback. Return None. Cleanup should be idempotent and release plugin-owned resources.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.validate_settings

```python
validate_settings(self, callback: SettingsValidator) -> None
```

Register one settings validator. The callback receives (settings, check_connection) and returns None or raises a safe PluginError. Never expose secrets in the error.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.register_provider

```python
register_provider(self, callback: Provider, *, output_token_limit: bool=False, image_input: Callable[[str], ImageInputCapability | None] | None=None) -> None
```

Declare whether this provider enforces host output budgets at its API.

A bounded request must never be sent without its limit. Providers opt
in only if they transmit request.max_output_tokens to the model API.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.register_image_editor

```python
register_image_editor(self, callback, *, capability, validate_settings, model_setting='image_model') -> None
```

Register a synchronous ImageEditRequest/settings -> ImageEditResponse callback, a model -> ImageEditCapability | None capability lookup, a settings validator and the setting name that selects the image model. Capability lookup must not make inference calls. Returns None.

Separate optional modality; no inference in capability callbacks.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.on

```python
on(self, event: str, callback: Hook) -> None
```

Register a synchronous Hook(payload, settings) -> None for translation.before, translation.after, editor.before_save or editor.after_save. Multiple callbacks may be registered for an event. Return None.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.register_action

```python
register_action(self, name: str, callback: Action) -> None
```

Register a unique manifest-declared action name and Action(context, payload, settings) callback. The callback result must be serializable for its consumer. Return None.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.register_format

```python
register_format(self, adapter) -> None
```

Register a FormatAdapter with api_version=1 and a unique format_id beginning with plugin_id:. Optional validate_config(config) must also be synchronous. Return None.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.register_archive_codec

```python
register_archive_codec(self, codec) -> None
```

Register an ArchiveCodec with a unique codec_id beginning with plugin_id:. The host validates the codec contract. Return None.

#### PluginContext.register_package_codec

```python
register_package_codec(self, codec) -> None
```

Register a PackageCodec with a unique codec_id beginning with plugin_id:. Package API 2 requires explicit NativePackageContext. Return None.

#### PluginContext.register_image_codec

```python
register_image_codec(self, codec) -> None
```

Register an ImageCodec with a unique codec_id beginning with plugin_id:. Return None.

#### PluginContext.register_game_profile

```python
register_game_profile(self, profile) -> None
```

Register a validated GameProfile whose profile_id begins with plugin_id:. Return None.

#### PluginContext.on_start

```python
on_start(self, callback: Callable[[], None]) -> None
```

Register one synchronous zero-argument startup callback. Acquire resources here or lazily in an admitted callback; setup itself only registers declarations. Return None.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.migrate_data

```python
migrate_data(self, callback: Callable[[int, dict], dict]) -> None
```

Register the current storage-upgrade callback (old_version: int, data: dict) -> dict. It must return a new valid object and preserve the meaning of existing plugin data. Registration returns None.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.migrate_settings

```python
migrate_settings(self, callback: Callable[[int, dict], dict]) -> None
```

Register the current settings-upgrade callback (old_version: int, settings: dict) -> dict. Keep it pure and preserve private credentials. Registration returns None.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### PluginContext.register_project_transfer

```python
register_project_transfer(self, *, data_version: int, export: 'ProjectExporter', validate: 'ProjectValidator', import_data: 'ProjectImporter', remap: 'ProjectRemapper') -> None
```

Opt in to portable project content using four pure sync callbacks.

Export must build an explicit allowlist from project storage. Settings,
installation storage, credentials and arbitrary code are never inputs.
Portable data_version is independent from the native storage version.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

### Settings

```python
Settings = dict[str, Any]
```

### SettingsValidator

```python
SettingsValidator = Callable[[Settings, bool], None]
```

### HookPayload

```python
HookPayload = dict[str, Any]
```

### Provider

```python
Provider = Callable[[TranslationRequest, Settings], TranslationResponse]
```

### Hook

```python
Hook = Callable[[HookPayload, Settings], None]
```

### Action

```python
Action = Callable[[ActionContext, dict[str, Any], Settings], Any]
```

### ActionContext

Host-authorized identity. A global action has project_id=None.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `project_id` | `str or None` | Required |
| `user_id` | `int or None` | Required |
| `is_admin` | `bool` | Required |
| `server_port` | `int or None` | `None` |


## Provider requests, results and image envelopes

[Try the offline provider](plugin-tutorial.md#import-translate-edit-and-export-a-synthetic-document) · [Back to task finder](#find-the-contract-for-a-task)

A provider callback returns TranslationResponse with nonblank text and a nonnegative integer tokens count. Forward the host-requested response protocol and timeout; when max_output_tokens is present, a registered bounded provider must enforce that value in its actual transport. A callback must complete synchronously and must not hide extra requests/retries. Image capability callbacks describe already known model capabilities and perform no inference.

### TranslationRequest

One provider input. project_id is a catalog ID, or None for an
installation-scoped synthetic diagnostic. file_key is relative. A request
with no project never grants access to the host's project services.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `system` | `str` | Required |
| `user` | `str` | Required |
| `project_id` | `str or None` | Required |
| `file_key` | `str` | Required |
| `batch_id` | `str` | Required |
| `surface` | `str` | `'translator'` |
| `timeout` | `float` | `120` |
| `attempt` | `int` | `0` |
| `source_locale` | `str` | `'en'` |
| `target_locale` | `str` | `'pl'` |
| `actor_id` | `int or None` | `None` |
| `max_output_tokens` | `int or None` | `None` |
| `images` | `tuple[ProviderImage, ...]` | `()` |

### TranslationResponse

| Field | Type | Default / requirement |
| --- | --- | --- |
| `text` | `str` | Required |
| `tokens` | `int` | `0` |

### ProviderImage

Host-authored immutable image input; no paths, URLs or credentials.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `data` | `bytes` | Required |
| `mime` | `str` | Required |
| `width` | `int` | Required |
| `height` | `int` | Required |
| `sha256` | `str` | Required |

### ImageInputCapability

One verified model's input envelope and conservative per-image tokens.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `max_images` | `int` | `1` |
| `max_bytes` | `int` | `128 * 1024` |
| `max_edge` | `int` | `1024` |
| `input_token_bound` | `int` | `32768` |

#### ImageInputCapability.public

```python
public(self)
```

Return the public bounded model capability dict, including the accepted PNG/JPEG MIME types.

### EditableImage

Verified full-resolution input/output; the manager also decodes bytes.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `data` | `bytes` | Required |
| `mime` | `str` | Required |
| `width` | `int` | Required |
| `height` | `int` | Required |
| `sha256` | `str` | Required |

### ImageEditCapability

Registered model envelope and worst-case token reservations per edit.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `max_bytes` | `int` | `32 * 1024 * 1024` |
| `max_edge` | `int` | `8192` |
| `max_pixels` | `int` | `16000000` |
| `input_token_bound` | `int` | `65536` |
| `output_token_bound` | `int` | `65536` |

#### ImageEditCapability.public

```python
public(self)
```

Return the public edit capability dict, token bounds and accepted PNG/JPEG MIME types.

### ImageEditRequest

| Field | Type | Default / requirement |
| --- | --- | --- |
| `image` | `EditableImage` | Required |
| `prompt` | `str` | Required |
| `model` | `str` | Required |
| `project_id` | `str` | Required |
| `batch_id` | `str` | Required |
| `actor_id` | `int` | Required |
| `timeout` | `float` | `120` |
| `surface` | `str` | `'graphics_image_edit'` |
| `preserve_dimensions` | `bool` | `True` |

### ImageEditResponse

| Field | Type | Default / requirement |
| --- | --- | --- |
| `image` | `EditableImage` | Required |
| `tokens` | `int` | `0` |


## Invocation and scoped host services

Obtain these services from `context.host`; their protocol type declarations live in `scriptneko.sdk.services`. The public HostServices object exposes `invocation`, `documents`, `jobs`, `storage`, `formats` and `enrichment`.

### Invocation

| Field | Type | Default / requirement |
| --- | --- | --- |
| `project_id` | `str or None` | `None` |
| `actor_id` | `int or None` | `None` |
| `request_id` | `str` | `''` |
| `surface` | `str` | `'setup'` |
| `readonly` | `bool` | `True` |
| `cancellation` | `Cancellation` | `field(default_factory=Cancellation, compare=False)` |

### Cancellation

Cooperative cancellation. It cannot undo an external API request.

#### Cancellation.__init__

```python
__init__(self, requested: Callable[[], bool]=lambda: False)
```

requested is a synchronous zero-argument predicate. The default never requests cancellation. Construction returns a cancellation token; reading requested calls the predicate.

#### Cancellation.requested

```python
requested(self) -> bool
```

Read-only boolean property. It evaluates the current cooperative cancellation predicate.

#### Cancellation.check

```python
check(self) -> None
```

Return None while work is admitted; otherwise raise PluginError(code="cancelled"). Cancellation does not undo a provider request already dispatched.

Direct source-defined validation errors: `PluginError`. Called validators may also raise their documented domain errors.

### HostServices

| Field | Type | Default / requirement |
| --- | --- | --- |
| `documents` | `Documents` | Required |
| `jobs` | `Jobs` | Required |
| `storage` | `Storage` | Required |
| `formats` | `Formats` | Required |
| `enrichment` | `Enrichment` | Required |

#### HostServices.invocation

```python
invocation(self) -> Invocation
```

Read-only Invocation for the active callback. Access outside an admitted callback raises PluginError(code="context"). Do not cache it across invocations.

### DocumentChange

| Field | Type | Default / requirement |
| --- | --- | --- |
| `document_id` | `str` | Required |
| `entry_id` | `int` | Required |
| `expected_revision` | `int` | Required |
| `changes` | `dict[str, Any]` | Required |

### Documents

#### Documents.list

```python
list(self, *, limit: int=50, offset: int=0) -> dict
```

Return {items, total, limit, offset}; each document item has id and file_key. limit is 1–100 and offset is 0–2147483647. No filesystem path is accepted. Requires documents.read and current-project access.

#### Documents.entries

```python
entries(self, document_id: str, *, limit: int=100, offset: int=0) -> dict
```

Return {items, limit, offset} for one canonical document_id in the current project. Each item uses the public entry projection described above. limit is 1–100 and offset is 0–2147483647. Requires documents.read; an absent/cross-project document raises PluginError(code="not_found").

#### Documents.apply

```python
apply(self, changes: builtins.list[DocumentChange], operation_id: str) -> dict
```

Apply DocumentChange values atomically through the document owner and return its receipt dict with public entries. Each change carries expected_revision; operation_id identifies the exact durable command. Requires documents.write, project access and an active writable action invocation.

### Jobs

#### Jobs.list

```python
list(self) -> list[dict]
```

Return visible job dicts for the current project with private folder data omitted. Requires jobs.read and project administrator access.

#### Jobs.get

```python
get(self, job_id: str) -> dict
```

Return the visible job snapshot for canonical job_id, with private folder data omitted. Requires jobs.read and project administrator access; an absent/cross-project job raises PluginError(code="not_found").

#### Jobs.control

```python
control(self, job_id: str, action: str, *, confirm_retry: bool=False) -> dict
```

Return the job-control snapshot with private folder data omitted. action is pause, resume or cancel. confirm_retry must be boolean and explicitly acknowledges a retry where the job owner requires it. Requires jobs.control, project administrator access and an active writable action invocation.

### Storage

JSON object per plugin and current project (or installation for global actions).

#### Storage.read

```python
read(self) -> dict
```

Return a detached JSON object in this plugin/current-project namespace, or the installation namespace for a global invocation. Installation storage requires an administrator. Both scopes require `storage`.

#### Storage.update

```python
update(self, transform: Callable[[dict], dict]) -> dict
```

Pass the current detached dict to a synchronous transform, validate its returned dict and commit it atomically. Return the committed dict. Requires storage and a writable invocation.

### Formats

#### Formats.parse

```python
parse(self, format_id: str, raw: bytes, config: Mapping) -> Any
```

Parse raw bytes with the registered format_id and config, returning its Document snapshot. Requires formats; no path or file handle is exposed.

#### Formats.render

```python
render(self, document: Any, translations: Mapping[str, str], config: Mapping) -> bytes
```

Render a Document with key-to-text translations and config, returning bytes. Requires formats. An empty projection must preserve original bytes.

### Enrichment

Host-owned project import; validated staged previews never modify the project.

Images are bounded bytes obtained before preview. Apply reauthorizes and uses
the saved preview, revisions and operation receipt in one host transaction.

#### Enrichment.read

```python
read(self) -> dict
```

Return the canonical project-enrichment snapshot; requires project.read and project administrator access.

#### Enrichment.image_thumbnail

```python
image_thumbnail(self, data: bytes, profile: ThumbnailProfile='portrait') -> ImageThumbnail
```

Return {data, mime, sha256}, a bounded WebP UI thumbnail for portrait or cover display. Input must be nonempty original image bytes up to 5 MiB. Requires enrichment.prepare and an active writable administrator action; a new-project global action is permitted. Do not use thumbnail bytes as full-resolution import data.

#### Enrichment.preview

```python
preview(self, proposal: EnrichmentProposal) -> dict
```

Validate and stage the supplied EnrichmentProposal without changing the project. Return the saved preview dict. Requires enrichment.prepare, project administrator access and an active writable action invocation.

#### Enrichment.apply

```python
apply(self, preview_id: str, operation_id: str) -> dict
```

Apply the saved preview_id using a durable operation_id and return the canonical receipt. The host rechecks revisions, project access and selected fields. Requires enrichment.apply, project administrator access and an active writable action invocation.


## Enrichment proposal values

### ProjectSource

| Field | Type | Default / requirement |
| --- | --- | --- |
| `namespace` | `str` | Required |
| `id` | `str` | Required |
| `url` | `str` | Required |
| `label` | `str` | Required |
| `license` | `str` | Required |
| `snapshot_sha256` | `str` | Required |

### CharacterProposal

| Field | Type | Default / requirement |
| --- | --- | --- |
| `source_id` | `str` | Required |
| `target_id` | `str or None` | Required |
| `name` | `str` | Required |
| `gender` | `str` | Required |
| `desc` | `str` | Required |
| `aliases` | `list[str]` | Required |
| `speakers` | `list[str]` | Required |
| `selected_fields` | `NotRequired[list[str]]` | `Optional key` |

### ImageProposal

| Field | Type | Default / requirement |
| --- | --- | --- |
| `data` | `bytes` | Required |
| `source_url` | `str` | Required |

### ThumbnailProfile

```python
ThumbnailProfile = Literal['portrait', 'cover']
```

### ImageThumbnail

A bounded UI representation; never use its bytes as original import data.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `data` | `bytes` | Required |
| `mime` | `Literal['image/webp']` | Required |
| `sha256` | `str` | Required |

### PortraitProposal

| Field | Type | Default / requirement |
| --- | --- | --- |
| `source_id` | `str` | Required |

Inherits the fields and methods of `ImageProposal`.

### GlossaryProposal

| Field | Type | Default / requirement |
| --- | --- | --- |
| `term` | `str` | Required |
| `translation` | `str` | Required |
| `notes` | `str` | Required |

### EnrichmentProposal

| Field | Type | Default / requirement |
| --- | --- | --- |
| `source` | `ProjectSource` | Required |
| `characters` | `list[CharacterProposal]` | Required |
| `story_context` | `NotRequired[str]` | `Optional key` |
| `glossary` | `NotRequired[list[GlossaryProposal]]` | `Optional key` |
| `cover` | `NotRequired[ImageProposal]` | `Optional key` |
| `portraits` | `NotRequired[list[PortraitProposal]]` | `Optional key` |
| `replace` | `NotRequired[list[str]]` | `Optional key` |


## Manifest types

Import `Manifest`, `Capability` and `Service` from `scriptneko.sdk`.
The `UIAssets` table describes the nested shape of `Manifest.ui`. Keep
plugin imports on the public SDK. The [plugin JSON schema](../../../schemas/plugin-v2.schema.json)
validates identity, capabilities, settings, services and UI assets.

### Manifest

| Field | Type | Default / requirement |
| --- | --- | --- |
| `id` | `str` | Required |
| `name` | `str` | Required |
| `version` | `str` | Required |
| `api_version` | `Literal[2]` | Required |
| `capabilities` | `list[Capability]` | Required |
| `min_sdk` | `NotRequired[str]` | `Optional key` |
| `entrypoint` | `NotRequired[str]` | `Optional key` |
| `description` | `NotRequired[str]` | `Optional key` |
| `enabled_by_default` | `NotRequired[bool]` | `Optional key` |
| `priority` | `NotRequired[int]` | `Optional key` |
| `services` | `NotRequired[list[Service]]` | `Optional key` |
| `formats` | `NotRequired[list[str]]` | `Optional key` |
| `archive_codecs` | `NotRequired[list[str]]` | `Optional key` |
| `package_codecs` | `NotRequired[list[str]]` | `Optional key` |
| `image_codecs` | `NotRequired[list[str]]` | `Optional key` |
| `game_profiles` | `NotRequired[list[str]]` | `Optional key` |
| `game_profiles_file` | `NotRequired[str]` | `Optional key` |
| `game_profile_catalog` | `NotRequired[str]` | `Optional key` |
| `settings_version` | `NotRequired[int]` | `Optional key` |
| `data_version` | `NotRequired[int]` | `Optional key` |
| `settings` | `NotRequired[dict[str, dict]]` | `Optional key` |
| `actions` | `NotRequired[list[dict]]` | `Optional key` |
| `status_action` | `NotRequired[str]` | `Optional key` |
| `dependencies` | `NotRequired[dict[str, str]]` | `Optional key` |
| `ui` | `NotRequired[dict[Literal['dashboard', 'translator', 'editor'], UIAssets]]` | `Optional key` |

### Capability

```python
Capability = Literal['translation', 'vision', 'image_edit', 'hooks', 'actions', 'ui', 'auth_challenge', 'formats', 'archive_codecs', 'package_codecs', 'image_codecs', 'game_profiles']
```

### Service

```python
Service = Literal['documents.read', 'documents.write', 'jobs.read', 'jobs.control', 'storage', 'formats', 'project.read', 'enrichment.prepare', 'enrichment.apply']
```

### UIAssets

| Field | Type | Default / requirement |
| --- | --- | --- |
| `js` | `list[str]` | `Optional key` |
| `css` | `list[str]` | `Optional key` |
| `slots` | `list[Literal['characters.import', 'wizard.context', 'wizard.start', 'wizard.enrichment']]` | `Optional key` |
| `access` | `Literal['admin', 'project']` | `Optional key` |


## Portable project content

The four callbacks are pure synchronous transforms. Export an explicit project-content allowlist; do not include settings, credentials, installation storage or executable code. The host bounds portable JSON to 1 MiB and depth 40. ID maps are immutable source-to-destination mappings; remap only fields your plugin owns.

### JsonValue

```python
JsonValue : TypeAlias = None | bool | int | float | str | list['JsonValue'] | dict[str, 'JsonValue']
```

### JsonObject

```python
JsonObject : TypeAlias = dict[str, JsonValue]
```

### ProjectIdentity

```python
ProjectIdentity : TypeAlias = str | int
```

### ProjectExtension

| Field | Type | Default / requirement |
| --- | --- | --- |
| `plugin_id` | `str` | Required |
| `plugin_version` | `str` | Required |
| `data_version` | `int` | Required |
| `data` | `JsonObject` | Required |

### ProjectTransferContext

Host-created ID maps. Remap only references explicitly owned by a plugin.

All maps are source ID -> destination ID. Text, external IDs and filenames
must never be altered using generic string substitution. No actor, settings,
database handle or host services are made available to these callbacks.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `source_project_id` | `str` | Required |
| `target_project_id` | `str or None` | `None` |
| `document_ids` | `Mapping[str, str]` | `field(default_factory=dict)` |
| `entry_ids` | `Mapping[int, int]` | `field(default_factory=dict)` |
| `character_ids` | `Mapping[str, str]` | `field(default_factory=dict)` |
| `revision_ids` | `Mapping[int, int]` | `field(default_factory=dict)` |
| `version_ids` | `Mapping[int, int]` | `field(default_factory=dict)` |
| `row_ids` | `Mapping[str, Mapping[ProjectIdentity, ProjectIdentity]]` | `field(default_factory=dict)` |
| `source_plugin_version` | `str` | `''` |
| `target_plugin_version` | `str` | `''` |

### ProjectTransfer

| Field | Type | Default / requirement |
| --- | --- | --- |
| `data_version` | `int` | Required |
| `export` | `ProjectExporter` | Required |
| `validate` | `ProjectValidator` | Required |
| `import_data` | `ProjectImporter` | Required |
| `remap` | `ProjectRemapper` | Required |

### ProjectExporter

```python
ProjectExporter : TypeAlias = Callable[[JsonObject, ProjectTransferContext], JsonObject]
```

### ProjectValidator

```python
ProjectValidator : TypeAlias = Callable[[int, JsonObject, ProjectTransferContext], None]
```

### ProjectImporter

```python
ProjectImporter : TypeAlias = Callable[[int, JsonObject, ProjectTransferContext], JsonObject]
```

### ProjectRemapper

```python
ProjectRemapper : TypeAlias = Callable[[JsonObject, ProjectTransferContext], JsonObject]
```


## Document format and JSON span contracts

[Compare the original and the rendered file](plugin-tutorial.md#compare-the-two-exports) · [Back to task finder](#find-the-contract-for-a-task)

### Diagnostic

| Field | Type | Default / requirement |
| --- | --- | --- |
| `code` | `str` | Required |
| `message` | `str` | Required |
| `location` | `str` | `''` |
| `severity` | `str` | `'error'` |

### FormatError

#### FormatError.__init__

```python
__init__(self, code, message, location='')
```

### Unit

| Field | Type | Default / requirement |
| --- | --- | --- |
| `key` | `str` | Required |
| `source` | `str` | Required |
| `target` | `str or None` | `None` |
| `speaker` | `str or None` | `None` |
| `gender` | `str` | `'unknown'` |
| `order` | `int` | `0` |

Units returned in `Document.units` become ordinary managed dialogue entries
and can be selected by translation jobs. `Unit` has no editability or lock
field; an informational diagnostic does not lock an imported unit. Expose
only literals the renderer can safely change. Preserve opaque/read-only
literals in the original raw document and private state, and use a separate
inspection adapter when a broader projection is useful. Keep stable keys
and order for the editable import projection.

### Document

| Field | Type | Default / requirement |
| --- | --- | --- |
| `format_id` | `str` | Required |
| `raw` | `bytes` | Required |
| `units` | `tuple[Unit, ...]` | Required |
| `state` | `Any` | Required |
| `diagnostics` | `tuple[Diagnostic, ...]` | `()` |
| `api_version` | `int` | `1` |

#### Document.digest

```python
digest(self)
```

Read-only property returning the lowercase SHA-256 hex digest of document.raw.

### FormatAdapter

| Field | Type | Default / requirement |
| --- | --- | --- |
| `api_version` | `int` | Required |
| `format_id` | `str` | Required |

#### FormatAdapter.parse

```python
parse(self, raw: bytes, config: Mapping) -> Document
```

#### FormatAdapter.render

```python
render(self, document: Document, translations: Mapping[str, str], config: Mapping) -> bytes
```

### JsonNode

| Field | Type | Default / requirement |
| --- | --- | --- |
| `kind` | `str` | Required |
| `value` | `object` | Required |
| `start` | `int` | Required |
| `end` | `int` | Required |

### parse_json_spans

Parse one strict JSON value; strings/objects/arrays retain native spans.

Input is immutable Unicode with at most 64 MiB of UTF-8. Individual decoded
strings are limited to 16 MiB, keys to 64 KiB, aggregate strings to 64 MiB,
nesting to 128 and nodes (including keys) to 500,000. Objects and arrays are
immutable. Number values are exact lexical strings; booleans/null are native
True/False/None. Duplicate keys, trailing data and invalid Unicode fail.

```python
parse_json_spans(text)
```

Return the root JsonNode. kind is object, array, string, number, boolean or null; start/end are Python string offsets in the exact input. Invalid or oversized JSON raises FormatError with code json, limit or contract.

### json_field

Return an object child, or None for a missing field/non-object node.

```python
json_field(node, name)
```

Return a child JsonNode or None. name must be str; invalid name type raises FormatError(code="contract").

### json_literal

Return a literal Unicode string, or None for a non-string/missing node.

```python
json_literal(node)
```

Return the node string value or None. The result is text data, never an expression to evaluate.


## Game asset and package contracts

[Rebuild a synthetic message](game-plugin-tutorial.md#run-an-offline-one-edit-round-trip) · [Back to task finder](#find-the-contract-for-a-task)

Format API 1, Game Asset API 1 and Package Codec API 2 are independent current interfaces inside a plugin API 2 manifest. The host owns every stream and its lifetime. Empty replacements must reproduce native bytes exactly; replacement keys must belong to the inspected snapshot. NativePackageContext is explicit language intent, not a path or project handle.

### GAME_ASSET_API_VERSION

```python
GAME_ASSET_API_VERSION = 1
```

### ARCHIVE_BATCH_API_VERSION

```python
ARCHIVE_BATCH_API_VERSION = 1
```

### PACKAGE_CODEC_API_VERSION

```python
PACKAGE_CODEC_API_VERSION = 2
```

### MAX_GAME_SOURCES

```python
MAX_GAME_SOURCES = 8192
```

### GameAssetError

A safe diagnostic, without native decoder internals or credentials.

#### GameAssetError.__init__

```python
__init__(self, code, message, location='')
```

### ArchiveMember

| Field | Type | Default / requirement |
| --- | --- | --- |
| `key` | `str` | Required |
| `name` | `str` | Required |
| `size` | `int` | Required |
| `state` | `Any` | `field(default=None, repr=False, compare=False)` |

### ArchiveIndex

| Field | Type | Default / requirement |
| --- | --- | --- |
| `codec_id` | `str` | Required |
| `members` | `tuple[ArchiveMember, ...]` | Required |
| `state` | `Any` | `field(default=None, repr=False, compare=False)` |
| `api_version` | `int` | `1` |

#### ArchiveIndex.member

```python
member(self, key)
```

Return the ArchiveMember with the requested key using constant-time lookup. Raises GameAssetError(code="unknown_member") for a missing/invalid key.

Constant-time lookup; bulk archive import must not scan the directory per member.

Direct source-defined validation errors: `GameAssetError`. Called validators may also raise their documented domain errors.

### ArchiveCodec

| Field | Type | Default / requirement |
| --- | --- | --- |
| `api_version` | `int` | Required |
| `codec_id` | `str` | Required |
| `version` | `str` | Required |
| `can_write` | `bool` | Required |

#### ArchiveCodec.inspect

```python
inspect(self, source: BinaryIO, config: Mapping) -> ArchiveIndex
```

#### ArchiveCodec.read_member

```python
read_member(self, source: BinaryIO, index: ArchiveIndex, member_key: str, output: BinaryIO, config: Mapping) -> None
```

#### ArchiveCodec.rebuild

```python
rebuild(self, source: BinaryIO, index: ArchiveIndex, replacements: Mapping[str, BinaryIO], output: BinaryIO, config: Mapping) -> None
```

### ArchiveBatchCodec

`ArchiveBatchCodec` extends `ArchiveCodec`. Importing the batch symbols
requires SDK 2.23.0. Keep `read_member` for hosts that request one member.
Set the following codec field to opt in.

| Field | Type | Requirement |
| --- | --- | --- |
| `batch_read_api_version` | `Literal[1]` | Required |

#### ArchiveBatchCodec.read_members

```python
read_members(self, source: BinaryIO, index: ArchiveIndex,
             member_keys: tuple[str, ...],
             open_output: Callable[[str], ContextManager[BinaryIO]],
             config: Mapping) -> None
```

The provider must validate fresh private native metadata, complete typed public
index/lookup/config authority and requested body checksums before the first
`open_output(key)` callback. Write every requested member in exact sequence,
using one context-managed bounded writer at a time. Close the complete native
body/metadata/public proof after all callbacks, then return `None`. A mutable
source can use prehash/output/final-digest passes; identity, timestamps or a cache
hit do not replace fresh byte checks. Failed or incomplete closure aborts the
transaction. Keep the required ordinary `read_member` implementation.

The host registry entry point is:

```python
registry.read_members(identity, source, index, member_keys, consumer,
                      config=None, *, version=None, before_member=None) -> None
```

`before_member(member)` runs before buffer allocation and supports capacity and
cancellation checks. `consumer(member, raw: bytes)` receives captured identity,
name and size with `member.state is None`, after the writer is revoked and closed.
Both callbacks must return `None` synchronously. Consumer effects remain
provisional until the entire batch returns successfully; the host must preserve
staging, queue/manifest/frame budgets and atomic publication. Retained writers,
missing/duplicate/out-of-order outputs, nested contexts, async callbacks and
invalid opt-in metadata are contract errors. Codecs without opt-in use the
unchanged single-member fallback. A failed opted-in batch is never retried by
falling back. Changed export still compares every native member, including
unselected opaque entries.

### PackageCodec

| Field | Type | Default / requirement |
| --- | --- | --- |
| `api_version` | `int` | Required |
| `codec_id` | `str` | Required |
| `version` | `str` | Required |
| `can_write` | `bool` | Required |

#### PackageCodec.validate_context

```python
validate_context(self, config: Mapping, *, context: NativePackageContext) -> None
```

#### PackageCodec.inspect

```python
inspect(self, sources: Mapping[str, BinaryIO], config: Mapping, *, context: NativePackageContext) -> ArchiveIndex
```

#### PackageCodec.read_member

```python
read_member(self, sources: Mapping[str, BinaryIO], index: ArchiveIndex, member_key: str, output: BinaryIO, config: Mapping, *, context: NativePackageContext) -> None
```

#### PackageCodec.rebuild

```python
rebuild(self, sources: Mapping[str, BinaryIO], index: ArchiveIndex, replacements: Mapping[str, BinaryIO], outputs: Mapping[str, BinaryIO], config: Mapping, *, context: NativePackageContext) -> None
```

### NativePackageContext

Language intent only; no paths, project handles or implicit defaults.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `source_locale` | `str` | Required |
| `target_locale` | `str` | Required |

### native_context_from_dict

Read exactly the two-key source_locale / target_locale shape.

```python
native_context_from_dict(value)
```

Accept exactly the two language keys and return NativePackageContext. Both locale tags must already be canonical; raises GameAssetError(code="context") otherwise.

### native_context_to_dict

Return one fresh canonical shape, revalidating even a forged value.

```python
native_context_to_dict(context)
```

Validate NativePackageContext and return exactly source_locale and target_locale. Raises GameAssetError(code="context") on invalid values.

### CodecRef

| Field | Type | Default / requirement |
| --- | --- | --- |
| `codec_id` | `str` | Required |
| `version` | `str` | Required |
| `config` | `Mapping` | `field(default_factory=dict)` |

### GameAssetRule

| Field | Type | Default / requirement |
| --- | --- | --- |
| `pattern` | `str` | Required |
| `kind` | `str` | Required |
| `codec` | `CodecRef or None` | `None` |
| `excludes` | `tuple[str, ...]` | `()` |

### GameSource

| Field | Type | Default / requirement |
| --- | --- | --- |
| `name` | `str` | Required |
| `archive` | `CodecRef` | Required |
| `rules` | `tuple[GameAssetRule, ...]` | Required |
| `sha256` | `str or None` | `None` |

### NativeFile

| Field | Type | Default / requirement |
| --- | --- | --- |
| `name` | `str` | Required |
| `sha256` | `str or None` | `None` |

### GamePackage

The primary name identifies the group and must be a required input.
A package can contain 1–8192 physical files. A one-file package requires
SDK 2.26.0. In JSON, use `package` for the codec reference and `files` for
the inputs. In Python the corresponding field is `GamePackage.archive`.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `name` | `str` | Required |
| `archive` | `CodecRef` | Required |
| `files` | `tuple[NativeFile, ...]` | Required |
| `rules` | `tuple[GameAssetRule, ...]` | Required |

### GameProfile

| Field | Type | Default / requirement |
| --- | --- | --- |
| `profile_id` | `str` | Required |
| `version` | `str` | Required |
| `name` | `str` | Required |
| `engine` | `str` | Required |
| `edition` | `str` | Required |
| `sources` | `tuple[GameSource or GamePackage, ...]` | Required |
| `description` | `str` | `''` |
| `vndb_id` | `str or None` | `None` |
| `source_locales` | `tuple[str, ...] or None` | `None` |

A profile that limits dialogue source languages requires SDK 2.24.0. Supply
1–64 unique canonical tags of up to 128 characters each. Use an array in JSON
and a tuple in Python. Omit unknown `vndb_id` and unrestricted `source_locales`
from JSON. Both keys reject an explicit `null`.

### profile_from_dict

Validate community-authored JSON with one schema and no aliases.

```python
profile_from_dict(value)
```

Validate a current JSON profile object and return GameProfile. Reject unknown properties, invalid names/versions, duplicate physical files, incomplete packages and resource-limit violations with GameAssetError.

### profile_to_dict

Canonical portable profile snapshot. No plugin code or private state.

```python
profile_to_dict(profile)
```

Return a fresh canonical JSON-shaped GameProfile snapshot, including `vndb_id` and `source_locales` when present. Raises GameAssetError for a non-GameProfile input.

### SingleFileArchiveCodec

Expose a loose native file as member ``0`` and export its raw bytes.

The configuration contains exactly ``member_name``: a portable relative
name validated by the same policy as every archive member. All content is
streamed in bounded blocks. An inspected index belongs to its codec,
version, configuration and SHA-256 source snapshot.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `api_version` | `Source-defined` | `1` |
| `can_write` | `Source-defined` | `True` |

#### SingleFileArchiveCodec.__init__

```python
__init__(self, codec_id, version='1.0.0')
```

codec_id must be namespaced plugin_id:name and version must be a semantic version. Use this helper for one loose native file. Return a codec instance; invalid identity/version raises GameAssetError.

#### SingleFileArchiveCodec.validate_config

```python
validate_config(config)
```

Require exactly {"member_name": "relative/name.ext"}. Return None; reject unsafe names or unknown/missing configuration keys with GameAssetError.

Direct source-defined validation errors: `GameAssetError`. Called validators may also raise their documented domain errors.

#### SingleFileArchiveCodec.inspect

```python
inspect(self, source, config)
```

Return ArchiveIndex with one member key "0", original native bytes size/digest and the supplied portable member_name. source is a readable seekable binary stream. Invalid config, stream or limits raise GameAssetError.

#### SingleFileArchiveCodec.read_member

```python
read_member(self, source, index, member_key, output, config)
```

Write member "0" into the separate output stream and return None. Validate the exact inspected source/config snapshot; changed data raises GameAssetError(code="conflict"), an unknown key raises unknown_member.

#### SingleFileArchiveCodec.rebuild

```python
rebuild(self, source, index, replacements, output, config)
```

Write the original bytes for an empty replacement mapping, or the replacement stream at key "0", into a separate output. Return None. Source/output/replacement streams must be distinct. Unknown keys, changed snapshots and oversized data raise GameAssetError.


## Native image contracts and raster helpers

### ImageFrame

| Field | Type | Default / requirement |
| --- | --- | --- |
| `frame_id` | `str` | Required |
| `png` | `bytes` | Required |
| `width` | `int` | Required |
| `height` | `int` | Required |
| `state` | `Any` | `field(default=None, repr=False, compare=False)` |

### ImageDocument

| Field | Type | Default / requirement |
| --- | --- | --- |
| `codec_id` | `str` | Required |
| `raw` | `bytes` | Required |
| `frames` | `tuple[ImageFrame, ...]` | Required |
| `state` | `Any` | `field(default=None, repr=False, compare=False)` |
| `api_version` | `int` | `1` |

### ImageCodec

Pure native image transforms. Optional parallel_decode defaults to False.

Declaring True promises that decode is safe for concurrent invocations,
including independent configuration, native buffers and decoder state.
The host never calls encode in parallel.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `api_version` | `int` | Required |
| `codec_id` | `str` | Required |
| `version` | `str` | Required |
| `can_write` | `bool` | Required |

#### ImageCodec.decode

```python
decode(self, raw: bytes, config: Mapping) -> ImageDocument
```

#### ImageCodec.encode

```python
encode(self, document: ImageDocument, replacements: Mapping[str, bytes], config: Mapping) -> bytes
```

### RasterImageCodec

Native PNG/JPEG/WebP/BMP with deterministic, reversible atlas views.

``codec_id`` belongs to the registering plugin. Configuration selects one
explicit native format. WebP edits always encode lossless VP8L; unchanged
files retain their exact original bytes, including lossy VP8 input.

| Field | Type | Default / requirement |
| --- | --- | --- |
| `api_version` | `Source-defined` | `1` |
| `can_write` | `Source-defined` | `True` |
| `parallel_decode` | `Source-defined` | `True` |

#### RasterImageCodec.__init__

```python
__init__(self, codec_id, version='1.0.0')
```

Create a namespaced codec with a semantic version. Return a RasterImageCodec; invalid identity/version raises GameAssetError.

#### RasterImageCodec.validate_config

```python
validate_config(self, config)
```

Require exactly {"format": "png" | "jpeg" | "webp" | "bmp"}. Return None. WebP requires Pillow/libwebp; invalid config or missing decoding support raises GameAssetError.

#### RasterImageCodec.decode

```python
decode(self, raw, config)
```

Return ImageDocument with stable frame IDs, PNG host views and preserved native state. Raw bytes must match the explicit format. Native atlases split into bounded spatial views. Invalid bytes, unsupported variants or bounds raise GameAssetError.

#### RasterImageCodec.encode

```python
encode(self, document, replacements, config)
```

Return the native image bytes after frame-ID-to-PNG-byte replacements. Empty replacements return the original bytes exactly. Preserve the native dimensions and unchanged regions; edits that cannot be represented by the explicit format fail with GameAssetError.

### decode_png_rgba

Return (width, height, immutable RGBA8 bytes) from a validated PNG.

Normal frames retain SDK frame limits. Explicit ``atlas=True`` admits a
native canvas up to the document pixel budget; RasterImageCodec splits
that canvas into stable views before returning host image frames.

```python
decode_png_rgba(raw, *, atlas=False)
```

Return (width, height, immutable RGBA8 bytes). atlas=True explicitly admits a bounded native canvas for stable host views. Invalid PNG/layout or limits raise GameAssetError.

### encode_rgba_png

Encode bounded, untransformed RGBA8 bytes as a host PNG frame.

```python
encode_rgba_png(width, height, pixels)
```

Return PNG bytes for exactly width × height × 4 RGBA8 input bytes. No resizing or format substitution occurs. Invalid dimensions/pixels raise GameAssetError.

### decode_bc1_rgba

```python
decode_bc1_rgba(payload, width, height)
```

Decode one BC1/DXT1 level to immutable RGBA8 bytes. Supply exactly
`ceil(width / 4) * ceil(height / 4) * 8` bytes without a header. Each dimension
must be an integer from 1 to 8192 and the level may contain up to 33,554,432
pixels. Invalid geometry or storage raises `GameAssetError` with code
`bounds`. Decoder failures use `image`.

### encode_bc1_indices

```python
encode_bc1_indices(payload, width, height, pixels)
```

Pass the original BC1 level and exactly `width * height * 4` RGBA8 bytes.
An unchanged image returns the original payload. For each changed pixel,
the encoder selects an exact color from that block's original palette.
It preserves the endpoints and padding. An unavailable color raises
`GameAssetError` with code `representability`. Invalid pixel data uses
`image`. Neither BC1 helper accepts a cancellation argument.

### decode_bc3_rgba

Decode one complete standard BC3/DXT5 level to immutable straight RGBA8 bytes.

```python
decode_bc3_rgba(raw, width, height, *, cancellation=None)
```

`raw` must be immutable bytes containing exactly
`ceil(width / 4) * ceil(height / 4) * 16` native block bytes. Width and height
must be positive integers no greater than 8192, with at most 32 Mi pixels.
The result has exactly `width * height * 4` bytes in native raster row order.
Hidden RGB under zero alpha is preserved; out-of-image block padding is ignored.
No header parsing, gamma transform, premultiplication or format detection occurs.
An engine wrapper must establish the native format, mip extent and orientation.

The existing bundled Pillow BCN decoder receives only the explicit DXT5 mode
after the complete geometry/storage checks. Cancellation brackets each bounded
band of at most 128 rows. Invalid dimensions, block length, cancellation contract
or decoder output raise `GameAssetError`; cancellation exceptions propagate.

### encode_bc3_palette_indices

Encode exact visible RGBA8 changes using the original block palettes.

```python
encode_bc3_palette_indices(raw, width, height, rgba, *, cancellation=None)
```

The native input has the same complete-level contract as `decode_bc3_rgba`.
`rgba` must be immutable bytes of exactly `width * height * 4` length. Return
native BC3 bytes whose fresh decode equals every requested visible RGBA byte.
An unchanged request retains the original native bytes. Changed requests retain
all endpoints, unchanged blocks and padding selectors; only visible selectors
can change. Colors and alpha outside an original block palette raise
`GameAssetError` with code `representability`. Invalid types/geometry/storage
also raise `GameAssetError`; cancellation exceptions propagate.

This helper does not quantize, choose new endpoints or promise arbitrary image
translation. A native codec must preserve its header, mip identities, metadata
and unselected regions separately. It must also revalidate any caller-owned
document snapshot around callbacks before returning output.


## Local device client

```python
from scriptneko.sdk.local_device import LOCAL_DEVICE_API, LocalDeviceClient, luna_source
```

### LOCAL_DEVICE_API

```python
LOCAL_DEVICE_API = 2
```

### LocalDeviceClient

#### LocalDeviceClient.__init__

```python
__init__(self, base_url, project_id, token, timeout=3)
```

`base_url` must use HTTP on `127.0.0.1` or `[::1]` with an explicit port. A trailing slash is allowed. Omit credentials, other paths, query and fragment. project_id must be canonical UUID hex. token is the scoped device bearer credential. timeout is clamped to 0.1–10 seconds. Construction validates only; it performs no request.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

#### LocalDeviceClient.translate

```python
translate(self, content)
```

Accept a string of at most 10,000 characters. Validate the API 2 handshake and project identity, then return the exact/fuzzy translated text, or the original content for no match or connection/validation failure. Failure clears connected so the next call discovers identity again. No automatic text retry occurs.

Direct source-defined validation errors: `ValueError`. Called validators may also raise their documented domain errors.

### luna_source

Embed the tested dependency-free client, so Luna needs no host package.

```python
luna_source(base_url, project_id, token)
```

Return standalone Python source containing the validated numeric-loopback client and Luna TS adapter. The generated source contains the supplied scoped token: treat it as private installation material.


## Offline author harness

```python
from scriptneko.sdk.testing import exercise
```

### exercise

Validate a provider response and format round trips with caller fixtures.

formats contains (format_id, raw_bytes, config, translations) tuples.
archives contains (codec_id, raw_bytes, config, member_replacements) tuples.
packages contains (codec_id, physical_bytes_mapping, config, NativePackageContext,
                   member_replacements) tuples. Context is always explicit.
images contains (codec_id, raw_bytes, config, frame_replacements) tuples.
Native fixtures must fit within 64 MiB; use streaming integration tests for games.
No provider is called unless request is supplied explicitly.

```python
exercise(context, *, request=None, settings=None, formats=(), archives=(), packages=(), images=())
```

Return a list of provider responses or rendered/rebuilt fixture outputs in the supplied order. Invalid callbacks, changed identities, failed no-op round trips, unexpected byte/pixel changes, oversized native fixtures or socket use raise AssertionError or the original contract error. This harness is not an OS sandbox.


## Errors and uncertain outcomes

[Handle a lost reply in the browser](browser-sdk.md#actions-errors-and-retries) · [Back to task finder](#find-the-contract-for-a-task)

`PluginError(message, retryable=False, *, code="provider", uncertain=False)` exposes `retryable`, `code` and `uncertain` attributes. A host service conflict may also attach `current`, with entry values projected through the public entry shape. `FormatError` exposes `diagnostic` (`code`, `message`, `location`, `severity`). `GameAssetError` exposes `code` and `location`. Invalid constructor envelopes raise `ValueError`; callback shape/duplicate registration also raises `ValueError`. A method may propagate a domain error from a nested validator in addition to its direct checks.

Common host rejection codes are `context` (wrong/read-only invocation), `capability` (undeclared service), `cancelled`, `input`, `not_found`, permission/authorization errors and `conflict` (canonical state changed). An uncertain provider outcome requires reconciliation even when retryable is true. Never automatically resend an external request merely because a local timeout occurred.

### PluginError

A safe, user-visible error. Never include credentials or raw HTTP headers.

#### PluginError.__init__

```python
__init__(self, message, retryable=False, *, code='provider', uncertain=False)
```


## Browser plugin API

[Test a panel and its actions](browser-sdk.md#check-the-panel-before-changing-the-code) · [Back to task finder](#find-the-contract-for-a-task)

Browser plugins use the installed `ScriptNeko` global and register synchronously.
The setup callback receives a scoped `ScriptNekoHost`. Render text through DOM
text APIs, mount only declared slots, and dispose listeners/timers/resources.
`action` returns a Promise and has no automatic retry. Its default timeout is
120 seconds. Aborting the browser wait does not undo server effects.

The signatures below are the complete current plugin browser declarations,
with explanation here instead of source comments. `commandJournal` stores one
immutable JSON command (at most 256 KiB UTF-8) in this tab. Call `write` before
every transport attempt; false blocks transport. Clear only after a validated
receipt or explicit user resolution. Reads are clones. `projectState` reports
the canonical owner's readiness/dirty/busy state. Notify canonical owners after
an acknowledged enrichment receipt, preserving `configuration_revision`.

`wizard.read/write` access one plugin-owned field in the core wizard draft;
`write` accepts an object or null up to 256 KiB. `suggest` permits a 200-character
name or 100,000-character prompt while preserving user edits. `busy` locks
navigation during preparation and releases on disposal. `onReady` runs after a
canonical project exists; when `wizard.enrichment` is declared it waits for the
user to continue past that step. Return true only after work is acknowledged.
The unsubscribe and disposal callbacks remove the handler.

`t` reads the plugin language catalog and falls back to English. `on` delivers
each listener its own detail copy; unsubscribe is idempotent. The
`wizard:project-changed` detail contains `{projectId, active, gameProfile}`, where
gameProfile is null or `{profile_id, version, vndb_id?}`; metadata alone does not
authorize a network fetch.

```typescript
interface ScriptNekoHost {
    readonly surface: 'dashboard' | 'translator' | 'editor';
    readonly projectId: string | null;
    
    t(key: string, values?: Readonly<Record<string,string|number>>): string;
    
    mount(title: string, options?: {slot:'characters.import'|'wizard.context'|'wizard.start'|'wizard.enrichment'}): HTMLDivElement;
    
    readonly wizard?: ScriptNekoWizard;
    
    projectState(options?: {projectId?:string}): Readonly<{ready:boolean;dirty:boolean;busy:boolean}>;
    
    commandJournal<T extends Record<string,unknown>>(name:string, options:{projectId?:string;validate:(value:unknown)=>boolean}): ScriptNekoCommandJournal<T>;
    
    beforeEnrichmentApply(projectId?:string):boolean;
    enrichmentApplyState(projectId:string,busy:boolean):void;
    
    enrichmentApplied(snapshot: {project_id:string;revision:string;configuration_revision:string;[key:string]:unknown}):void;
    
    on<T = unknown>(event: string, listener: (detail: T) => void | Promise<void>): () => void;
    
    onDispose(cleanup: () => void): () => void;
    
    action<T = unknown>(name: string, payload?: Record<string, unknown>, options?: {projectId?:string}): Promise<T>;
}

interface ScriptNekoCommandJournal<T extends Record<string,unknown>> {
    read():T|null;
    write(command:T):boolean;
    clear():boolean;
    problem():string|null;
}

type ScriptNekoJSON = null | boolean | number | string | ScriptNekoJSON[] | {[key:string]:ScriptNekoJSON};

interface ScriptNekoWizard {
    
    read():Record<string,ScriptNekoJSON>|null;
    
    write(value:Record<string,ScriptNekoJSON>|null):Promise<boolean>;
    
    suggest(value:{name?:string;prompt?:string}):Promise<boolean>;
    
    busy(value:boolean):void;
    
    onReady(callback:(value:{projectId:string})=>Promise<boolean>|boolean):()=>void;
}

interface ScriptNekoSDK {
    readonly apiVersion: 2;
    readonly sdkVersion: "2.27.0";
    readonly surface: ScriptNekoHost['surface'];
    readonly projectId: string | null;
    readonly defaultProvider: string;
    readonly providers: ReadonlyArray<Readonly<{id: string; name: string}>>;
    selectProvider(select: HTMLSelectElement, id: string): void;
    
    register(id: string, setup: (host: ScriptNekoHost) => void | (() => void)): void;
    
    dispose(id: string): void;
}

declare const ScriptNeko: ScriptNekoSDK;
interface Window {readonly ScriptNeko: ScriptNekoSDK;}
```


## Browser HTTP client and errors

Use the installed `window.scriptNekoApi` client for documented endpoints.
`request` resolves to the response value and rejects with `ApiError`; `result`
returns the value or an `ApiFailure`. Empty responses must opt into
`responseType: "empty"` and accept only HTTP 204 as success. JSON requests use
`json`, while `signal` aborts the wait. `timeoutMs` defaults to 30,000; zero
disables it. There are no automatic retries. `raw` retains fetch response
compatibility without JSON parsing or an automatic timeout. Persist the value
from `operationId()` with its exact request until acknowledgement.

An `ApiError` exposes `code`, `status`, `requestId`, `current`, `uncertain` and
optional response `data`. `toResult()` returns the corresponding failure value.
On a conflict, use the current canonical snapshot; on an uncertain outcome,
reconcile the stable operation before sending another command.

```typescript
export interface Entry {
    id: number;
    project_id: string;
    document_id: string;
    unit_id: string;
    source_text: string;
    target_text: string | null;
    revision: number;
    is_locked: boolean | number;
    entry_status: 'untranslated' | 'translated' | 'edited' | 'approved';
}
export interface EditRequest {id: number; content: string; expected_revision: number; operation_id: string;}
export interface EditReceipt {success: true; entries: Entry[]; operation_id: string;}
export interface Suggestion {
    source_text: string; target_text: string; usage_count: number;
    match_type: 'exact' | 'normalized' | 'fuzzy'; similarity: number;
}
export interface ApiFailure {
    success: false; error: string; code: string; current?: unknown;
    request_id: string; uncertain: boolean;
}
export interface EditConflict extends ApiFailure {code: 'conflict'; current: Entry;}
export interface ApiError extends Error {
    name: 'ApiError'; code: string; status: number; requestId: string;
    current?: unknown; uncertain: boolean; data?: unknown;
    toResult(): ApiFailure;
}
export interface ApiOptions extends Omit<RequestInit, 'signal'> {
    json?: unknown;
    responseType?: 'json';
    signal?: AbortSignal;
    
    timeoutMs?: number;
}
export interface EmptyApiOptions extends Omit<ApiOptions, 'responseType'> {
    
    responseType: 'empty';
}
export interface ApiClient {
    request(path: string, options: EmptyApiOptions): Promise<null>;
    request<T>(path: string, options?: ApiOptions): Promise<T>;
    result(path: string, options: EmptyApiOptions): Promise<null | ApiFailure>;
    result<T>(path: string, options?: ApiOptions): Promise<T | ApiFailure>;
    
    raw(input: RequestInfo | URL, init?: RequestInit): Promise<Response>;
    
    operationId(): string;
}
declare global {
    interface Window {scriptNekoApi: ApiClient; scriptNekoOperationId(): string;}
}
```


## Current source declarations

The source downloads contain the exact installed declarations and implementations. They are technical code downloads; this reference is the current rendered guide.

- [`src/scriptneko/formats/__init__.py`](../../../src/scriptneko/formats/__init__.py)
- [`src/scriptneko/formats/contracts.py`](../../../src/scriptneko/formats/contracts.py)
- [`src/scriptneko/formats/json_spans.py`](../../../src/scriptneko/formats/json_spans.py)
- [`src/scriptneko/game_assets/__init__.py`](../../../src/scriptneko/game_assets/__init__.py)
- [`src/scriptneko/game_assets/context.py`](../../../src/scriptneko/game_assets/context.py)
- [`src/scriptneko/game_assets/contracts.py`](../../../src/scriptneko/game_assets/contracts.py)
- [`src/scriptneko/game_assets/packages.py`](../../../src/scriptneko/game_assets/packages.py)
- [`src/scriptneko/game_assets/raster.py`](../../../src/scriptneko/game_assets/raster.py)
- [`src/scriptneko/game_assets/batch_contracts.py`](../../../src/scriptneko/game_assets/batch_contracts.py)
- [`src/scriptneko/game_assets/bc1.py`](../../../src/scriptneko/game_assets/bc1.py)
- [`src/scriptneko/game_assets/bc3.py`](../../../src/scriptneko/game_assets/bc3.py)
- [`src/scriptneko/game_assets/single_file.py`](../../../src/scriptneko/game_assets/single_file.py)
- [`src/scriptneko/sdk/__init__.py`](../../../src/scriptneko/sdk/__init__.py)
- [`src/scriptneko/sdk/contracts.py`](../../../src/scriptneko/sdk/contracts.py)
- [`src/scriptneko/sdk/local_device.py`](../../../src/scriptneko/sdk/local_device.py)
- [`src/scriptneko/sdk/manifest.py`](../../../src/scriptneko/sdk/manifest.py)
- [`src/scriptneko/sdk/project_transfer.py`](../../../src/scriptneko/sdk/project_transfer.py)
- [`src/scriptneko/sdk/services.py`](../../../src/scriptneko/sdk/services.py)
- [`src/scriptneko/sdk/testing.py`](../../../src/scriptneko/sdk/testing.py)
- [`docs/plugin-sdk.d.ts`](../../../docs/plugin-sdk.d.ts)
- [`docs/frontend-sdk.d.ts`](../../../docs/frontend-sdk.d.ts)
