# Graphics access for AI clients

Project graphics are optional, off by default, and enabled in project settings.
Every graphics read and mutation checks the active account, project membership,
module switch and applicable graphics role. A private AI-chat grant does not
grant `graphics_editor` or `graphics_reviewer`.

## Internal chat

The complete mutation contract is now
[Graphics actions and transfers](GRAPHICS_AI_ACTIONS.md); image generation is
[a separate plugin capability](IMAGE_EDITING_PLUGINS.md). The chat and AI team
both use the canonical `graphics_actions` envelopes with explicit approval,
immutable host snapshots and one atomic writer. Specialized role prompts live
in AI-team settings as `prompts.dialogues` and `prompts.graphics`. Vision
capabilities declare a bound of 1–10 images per call. Private pixel runs use
the shared spending ledger and a separate `graphics_ai` permission.

The HTTP image-edit contract is
[`graphic-image-edits.openapi.json`](../../schemas/graphic-image-edits.openapi.json).

The bounded read tools `list_graphics` and `graphic_details` expose names,
relative game paths, descriptions, source/localized text, tags, immutable version
metadata and project comments. Lists contain at most ten assets. Details contain
ten paginated versions and comments. Large text is explicitly marked truncated;
translation proposals cannot use truncated source or target evidence. These
tools do not expose private human chats, disk paths or image bytes.

Metadata/text access works with every eligible text provider. It does not imply
that the model saw an image. **Analyze with AI**, next to a selected asset version,
attaches that exact version to the private project chat. The user must separately
approve costs before sending. Changing or removing the selection clears that
approval. The selected plugin declares the verified `image_input` capability
for its configured default or a specifically chosen model. A debounced,
authenticated `GET .../ai-assistant/model?provider&model` consults that registered
callback without inference or network requests. Unsupported models can still
analyze the textual asset facts. Changing provider/model clears cost approval.
Pending capability reads are aborted when the selection changes or chat closes;
late responses cannot enable a different model's send button.

The host derives a static JPEG, composites transparency onto a neutral surface,
removes metadata, preserves aspect ratio, and fits the image within 1024 pixels
per edge and 64 KiB. Difficult images can shrink further to fit the envelope.
The original download stays byte-for-byte intact. This is a reduced preview:
small text or details can be unreadable, and model results need human review.

`POST .../ai-assistant/turns` can carry
`graphic_image: {graphic_id, version_id}` alongside the normal confirmed-cost
command. Immutable derivative bytes, digest, original digest and selected version
are saved in the owning private turn before dispatch. Public facts expose only
the identities, digests, dimensions and `resized_preview:true`. The exact bytes
can be recovered after restart; received responses are parsed without repeating
an already paid call. Chat history, image journals and its paid ledger remain
excluded from project archives and support diagnostics.

Each paid dispatch reserves the provider-declared image token bound **in
addition to** system/user UTF-8 input, framing and enforced output limit. Both
calls of a turn reserve their own image input. Unknown usage retains the full
reservation across cancellation, restart and history erasure. This is an
application usage cap, not the provider account balance. Plugin/model, module
and project access are rechecked before dispatch and publication. Revoked
graphics access hides affected private history from later reads and context.

## Human-approved graphics actions

The model protocol uses only `graphics_actions:[{name,arguments,rationale}]`.
Names and exact argument shapes come from `domain/graphic_actions.py`; model
actions never contain an actor, project, operation, arbitrary URL or disk path.
The host validates asset/version/comment/task/tag/upload/job identities against
its supplied evidence. Collaborator assignment must reference a supplied member.
Complete immutable snapshots and catalogue/comment digests are held privately
by the host; they are omitted from model/browser facts to avoid duplicating
project text and consuming unnecessary input tokens. Model/browser evidence
contains the curated asset, version and comment data, not write authority.

The browser shows concrete changes, with a before/after comparison for localized
text and exact arguments under expandable details. The approval endpoint
`POST .../turns/{turn_id}/apply-graphics` takes
`{operation_id,action_indexes,confirm:true,confirm_cost?:true}`. Each selected
action is checked against current roles. The full selection, activity, action
receipts and private approval receipt commit in one caller-owned transaction.
Any concurrent snapshot change rejects the whole bundle. An identical operation
replays its durable receipt; changed intent or a new operation cannot reapply an
accepted action. Historical unapplied text proposals lacking the full snapshot
are retired by migration 56, without fabricating evidence or repeating paid calls.

`request_graphic_image_edit` requires a declared image-edit provider/model and
an explicit human cost checkbox. Members need `graphics_editor` plus the
separate `graphics_ai` role; the chat grant does not imply either permission.
The immutable source image and provider plan are prepared outside the writer.
The durable job and token reservation are queued atomically with any approved
metadata; the prompt is sealed to the final approved context. Provider inference
runs after commit. The ready image has a protected private preview and a second
human approval via `.../turns/{turn_id}/image-edits/{job_id}/apply`. That endpoint
accepts only a job belonging to the owning turn and delegates to the canonical
image apply operation. It saves a new localized draft version and preserves the
original, without another provider call. Uncertain paid outcomes are never
automatically repeated; usage reservations survive restart.

The chat's PNG/JPG file control uses the canonical private multipart staging
endpoint. The next chat start passes `graphic_upload:{upload_id}`; the host
revalidates account/project/expiry/ready state and captures its digest as facts.
`import_graphic` or `upload_graphic_version` publishes these verified bytes only
after human approval. The model never supplies image bytes or remote URLs.

## Remote MCP

`McpGraphics` exposes the complete closed graphics catalog through the existing
project-consented MCP endpoint. Exact schemas are generated from canonical
`ACTION_SCHEMAS`; the detailed transaction/staging contract is documented in
[GRAPHICS_AI_ACTIONS.md](GRAPHICS_AI_ACTIONS.md).

| Tool | Contract |
| --- | --- |
| Graphic/locale/versions/comments/tags/tasks/audit reads | Project-scoped pagination and complete item reads for truncated list content. |
| `get_graphic_image`, `get_graphic_image_chunk` | Metadata-free native MCP preview, or bounded original PNG/JPEG bytes with immutable whole-image SHA-256. |
| Metadata/text/comment/tag changes | Exact resource and source/localization/tag clocks; canonical history and mention notifications. |
| `create_graphic_task`, `link_graphic_task` | Atomic ordinary task link to the existing graphic/version/comment; image bytes are reused. |
| Version review, archive and confirmed purge | Current graphics roles, explicit review transitions and administrator-only byte purge. |
| Private upload begin/append/status/complete/cancel | Owner/project-bound, SHA-256 verified PNG/JPEG, 48 KiB chunks, 32 MiB total maximum, explicit expiry and reserved-capacity limits. |
| `import_graphic`, `upload_graphic_version` | Consume verified private input in the same writer as the canonical immutable image version; no URLs or client paths. |
| Image edit configuration/list/read/preview | Registered plugin/model capabilities and private job evidence; no paid inference. |
| `request_graphic_image_edit` | Explicit cost confirmation, `graphics_editor` plus `graphics_ai` for nonadministrators, exact image/context and hard budget reservation; durable queued inference. |
| `apply_graphic_image_edit`, `retire_graphic_image_edit` | Explicit application as a new unapproved draft, or private retirement retaining canonical versions and possibly paid token history. |

Reads require `scriptneko:read`, consent for that project and its current ACL.
Writes additionally require `scriptneko:write` and use a canonical graphics
service with the existing guarded work factory. Authority and deadline are
checked in the writer. The MCP server revalidates its token after image/fact
preparation before disclosure. Image output is a typed host-produced envelope;
ordinary tools cannot manufacture arbitrary protocol blocks. Ordinary metadata
does not include binary data. Only the explicitly requested bounded image-chunk
tool returns base64; image preview tools return native MCP image blocks.

MCP reads themselves do not call a paid provider or consume ScriptNeko API keys.
Pixel editing does call the selected registered plugin after explicit cost
approval and durable admission. Source, localization, account/role and provider
evidence are checked at dispatch and again before applying the result.
The external client's own inference arrangements are separate. MCP access does
not require the internal-chat switch or its member grant. It does require the
graphics module and the existing account/project OAuth authorization.

`create_graphic_task` delegates to `ProjectGraphics.task`, which invokes the
ordinary task command on the same guarded writer connection. Its bounded nested
task fields follow `create_task` (title, description, category, assignment,
priority, due date, labels, progress, checklist); it does not upload attachments
or create polls. Account/project task permissions remain authoritative. A failed
link or expired deadline rolls back the task, notifications, history and both
receipts. An uncertain response must be retried with the same operation identity
and identical arguments; an altered retry is rejected. Task creation itself does
not generate or edit image pixels and does not start a paid provider request.

## SDK 2.8 input images

API 2 remains the sole plugin contract. Python and browser SDK versions are
2.8.0. A provider with image input declares `vision` alongside `translation`,
requires `min_sdk: "2.8.0"`, and registers:

```python
from scriptneko.sdk import ImageInputCapability

def image_input(model):
    if model not in VERIFIED_MODEL_IDS:
        return None
    return ImageInputCapability(max_images=10,
                                input_token_bound=VERIFIED_UPPER_BOUND)

def setup(context):
    context.register_provider(generate, output_token_limit=True,
                              image_input=image_input)
```

The callback is synchronous, pure metadata lookup with no network requests.
Its bounds must describe the actual selected model and preprocessing sent by
the transport. `None` is authoritative text-only support. The host has no list
of provider names or vision models. `TranslationRequest.images` is an immutable
tuple of up to ten `ProviderImage` values: PNG/JPEG bytes, MIME, width, height
and SHA-256. A plugin declares an integer `max_images` between 1 and 10 for
each supported model; the host rejects requests above that model's bound.
Each image is bounded to 128 KiB, 1024 pixels per edge and one million pixels.
The manager verifies actual decoding, dimensions, metadata and
the declared model envelope before invoking the transport. Every image request
also requires a positive host output limit. Unknown model support or an invalid
capability rejects dispatch rather than silently dropping the image.

Built-in OpenAI sends a Responses `input_image` data URL with `detail:high`,
`store:false` and the host output bound. Its verified families are enumerated
inside the plugin; at the host's image dimensions the conservative bound is
32,768 image tokens, including the higher-cost tile model. The transport and
limits follow the official [OpenAI image-input guide](https://developers.openai.com/api/docs/guides/images-vision).

Gemini declares the verified configured model `gemini-3.8-flash`, sends a binary
SDK part with explicit high media resolution, disables hidden SDK retries and
reserves 2,048 image tokens. The documented high-resolution image envelope is
1,120 tokens; the registration adds headroom. See Google's
[media-resolution contract](https://ai.google.dev/gemini-api/docs/media-resolution).
The DeepSeek plugin remains text-only. A future plugin/model can participate by
declaring and testing this same contract; it does not require host branching.

Offline acceptance covers real PNG/JPEG decoding, metadata removal, exact
transport payloads, strict native MCP serialization, current consent and roles,
private snapshots, retained unknown charges, source conflicts, atomic selections
and human confirmation. Provider transports use synthetic keys and mocked APIs.
No external paid model call is part of the automated test suite.
