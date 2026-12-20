# AI graphics workflows in V3

Enable Graphics in the main project settings. Text models can read descriptions/propose actions; actual image analysis requires a vision-capable plugin. Select Graphics, assets and roles in the AI team. Each role has separate editable image/dialogue instructions; technical output framing is host-provided.

Team/chat actions cover comments, text/notes, metadata/tags, tasks/links, version review and prepared PNG/JPG upload. Approval/automatic execution follows the selected workflow policy. Canonical revision checks block stale proposals rather than overwrite another contributor. A collaborator reviews the prepared version in its actual run with their permissions. Private chat files/general staging remain owner-bound.

## Automatic image editing

Open **Edit image with AI** in asset details, select image plugin/model and describe the change. Inspect token reservation before any paid request, then explicitly authorize cost. Output appears as a private preview. Approving/saving appends a localized draft version; originals/earlier versions remain.

The bundled OpenAI plugin implements image editing. Configure its supported image_model/key in provider settings. Text-provider configuration does not substitute image-editor credentials. Paid edits require administrator or both project permissions: Graphics editor and AI image editing. Chat permission alone is insufficient.

Graphics share the AI-chat spending ledger/limits. Reservation includes instructions, images and the plugin's maximum declared output. Conservative model bounds can exceed the default account cap; administrators must deliberately increase global chat budgets and, if needed, project-person limits. Chat itself need not be enabled for image editing. Token reservation constrains app usage; it is neither a currency quote nor provider account balance.

Events refresh previews. Auxiliary reconciliation runs only with visible dialog/active request, every 20–60 seconds, never continuously for closed dialogs. Cancel before dispatch prevents the call; after dispatch it cannot undo cost but discards private output. Uncertain interrupted requests are never automatically retried.

MCP uses the same tools, roles, budgets, versions and writes. Graphics support binary image reads, safe prepared-file upload, edit scheduling/result approval. Canonical changes appear in image history and linked tasks.

Private inputs/results/staging/keys/spending records are excluded from project ZIP/support reports. Saved draft/approved versions use ordinary graphics export. Diagnostics expose worker availability and safe error codes.

Contracts: [Actions/staging](../development/GRAPHICS_AI_ACTIONS.md), [image editor plugin](../development/IMAGE_EDITING_PLUGINS.md), [HTTP](../../schemas/graphic-image-edits.openapi.json).
