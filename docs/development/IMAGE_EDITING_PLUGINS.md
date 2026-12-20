# Image editing plugins — SDK 2.8

Image editing is a separate declared capability. A translation or vision
provider does not automatically become an image editor. Its Python manifest
declares `image_edit`, `min_sdk: "2.8.0"`, and a public string setting such as
`image_model`. Register the editor in `setup`:

```python
from scriptneko.sdk import ImageEditCapability, ImageEditResponse, PluginError

def capabilities(model):
    if model == 'my-supported-image-model':
        return ImageEditCapability(input_token_bound=65536,
                                   output_token_bound=65536)
    return None

def validate_settings(settings):
    # Pure validation: no network, payment or mutation.
    if not settings.get('api_key') or capabilities(settings['image_model']) is None:
        raise PluginError('Configure an API key and supported image model', code='input')

def edit(request, settings):
    # Send exactly one bounded provider request; no automatic paid retry.
    # Validate the response and construct an EditableImage with real decoded
    # dimensions, SHA-256, PNG/JPEG MIME and immutable bytes.
    output, reported_tokens = bounded_provider_edit(request, settings)
    return ImageEditResponse(output, reported_tokens)

def setup(context):
    context.register_image_editor(edit, capability=capabilities,
                                  validate_settings=validate_settings,
                                  model_setting='image_model')
```

`ImageEditRequest` contains immutable `image`, `prompt`, `model`, `project_id`,
`batch_id`, `actor_id`, `timeout`, `preserve_dimensions` and the fixed surface
`graphics_image_edit`. The input has full-resolution validated PNG bytes;
no filesystem paths, remote image URLs or credentials appear in model content.
The manager invokes the plugin with a read-only host scope. An editor returns
pixels; it cannot publish them through this scope.

The host accepts at most 32 MiB, 8192 pixels per edge and 16 million pixels,
and enforces any tighter registered per-model envelope. Prompts are limited to
32000 characters and 64000 UTF-8 bytes. Each token bound is positive and at most
1 million. Report zero usage when the provider does not disclose it; the host
then retains the worst-case reservation rather than assuming the call was free.
Decode untrusted responses before returning them. Raise a sanitized
`PluginError(..., uncertain=True)` after a connection failure or any response
whose paid outcome cannot be confirmed. Never include keys or provider bodies
in exceptions, log messages or user-facing diagnostics.

The built-in OpenAI plugin implements multipart `POST /v1/images/edits`, a
single PNG output, registered image models and bounded streaming responses.
Its helper is `plugins/ai/openai/image_editor.py`. It declares Pillow and requests
as exact dependencies. A configured key and sufficient shared AI token budget
are required; the application never silently increases spending limits.

User operations are documented in [GRAPHICS_AI_ACTIONS](GRAPHICS_AI_ACTIONS.md).
Starting paid edits requires administrator authority or both `graphics_editor`
and `graphics_ai`. An existing chat grant does not add either graphics role.
The dispatch boundary atomically rechecks grants, provider, source and text
context after preparation. A cancellation before that boundary prevents the
paid call. Cancellation after it cannot undo the provider request; the private
output is discarded, and actual or unknown cost remains in the shared ledger.

MCP and internal assistants enqueue the same durable job after explicit cost
approval. Its output stays private until a second, human approval stores a new
localized draft version. Originals and earlier versions remain unchanged.
CAS checks also cover localization text, notes, revision and target language.
Restart recovery finishes received outputs locally and never repeats an
unconfirmed paid request. Staged uploads and private job inputs/outputs are
excluded from project ZIP packages and support reports. A published draft is
part of normal graphics history and exports.
