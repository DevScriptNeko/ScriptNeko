# Project graphics localization

Status: implemented in V3, schema V55, 12 October 2026.

Project images are an optional localization aggregate, owned by the host and
disabled by default. Originals and edited versions retain their exact bytes;
an immutable version refers to a project-scoped blob and a specific source
version. Text localization, reviews, comments, tags and ordinary task links
have separate revisions and scoped foreign keys. Replacing a source makes
its older approved localizations stale. Purge requires explicit administrator
confirmation and preserves historical metadata.

Membership permits reading and discussion. Graphics editing and reviewing
require separate project roles. Dialogue writes require a text role. V55
records existing unranked V54 members' implicit translation permission as an
explicit translator rank once; current authorization has no legacy fallback.
Guest editor links do not expose graphics, including through task links.

Tasks use their existing command pipeline inside the graphics writer. The task,
link, notifications, operation receipt and history commit together. Realtime
delivery runs after commit and does not turn a committed write into a failed
command. Exact retries still verify current authority.

Portable project ZIP has an explicit closed graph codec with new identities,
historical participant attribution and verified image bytes. A separate delivery
ZIP contains currently approved files for a language and an explicit missing
inventory. User text is never interpreted as a reference or filesystem path.
PackageLimits owns archive, staging and free-space policy.

Schema V63 adds withdrawal of localized versions. A tombstone hides the version
from selectors and new editing, review, AI and task-link commands. All originals,
including earlier source revisions, are protected by service and SQLite checks.
An editor may withdraw a draft; an approved version requires both editing and
review permission. Asset, review and localization revisions fence concurrent
writes. Clearing the current version resets work to `todo`; withdrawing an older
approved version preserves a newer draft and clears only its delivery approval.
No previous image is selected automatically.

Withdrawal retains immutable rows and blobs, comment/review history, existing
task image URLs, private image-edit evidence and frozen AI/native snapshots.
Retained versions still count toward storage and the 100-version safety limit.
The tombstone and audit event travel with project export/import, with scoped
identity remapping and rejection of pointers to withdrawn versions. This is
distinct from the administrator's existing archived-asset byte-purge operation.

AI chat receives bounded authorized facts and an explicitly selected reduced
image. Vision is a model capability declared by a provider plugin through SDK
2.7; a provider name alone grants no image support. Paid dispatch reserves an
image token bound and requires consent. Text changes are proposals applied
only after confirmation and revision checks. MCP exposes scoped metadata,
actual bounded ImageContent and guarded comment/text commands. Both use the
same graphics service; neither writes an image transformation on its own.

See [module contracts](../development/PROJECT_GRAPHICS.md),
[AI contracts](../development/GRAPHICS_AI.md) and
[implementation plan](../v3/PROJECT_GRAPHICS_IMPLEMENTATION_PLAN.md).
