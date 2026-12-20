# Proofreading and spelling

## Current spelling policy

Global Settings → Spellcheck is a personal, account-wide policy. Its `enabled`
and `language` values apply to every project, the browser editor and the native
overlay. An empty language selects the current project's target language. A
specific language never silently falls back to a different installed dialect.
Guests can enable browser spelling for their current page without an account
write. Project configuration and other users' settings remain independent.

`/api/v1/settings/spelling` is a session-authenticated, CSRF-protected boundary;
its contract is in `schemas/spelling-settings.openapi.json`. It does not expose
provider keys or the administrator's global configuration. Writes require a
revision and operation ID. The browser retains an unconfirmed command and retries
that same command; refreshing the dictionary inventory preserves the draft and
its original revision. Explicit reload confirms discarding a draft/pending save.

The browser editor uses the browser's spellchecker. Native spelling uses Windows
Spell Checking API on the local machine; dictionaries are installed by Windows.
Dictionary download opens Windows language settings and does not silently install
packages. The server permits this operation only through a direct loopback
connection in the local profile. Remote users see browser guidance and cannot
inspect or alter dictionaries on the host computer.

Native clients receive spelling preferences through their authorized state read.
Account changes invalidate those clients through the existing event stream;
there is no additional periodic spelling-settings poll. Browser tabs share
account-scoped change notifications and reload authoritative values. Editing a
draft never silently changes its base revision after a notification.

## Next improvements, in order of value

1. **Spelling suggestions:** expose Windows replacement suggestions and add a
   context menu to native errors. Support ignoring a word and a personal dictionary
   through a documented local service. The current checker returns error ranges;
   suggestions and a personal dictionary have not been implemented.
2. **Project vocabulary:** use approved glossary terms and character names to
   reduce false positives. Keep project vocabulary distinct from personal words;
   a mistaken translation must not become accepted vocabulary automatically.
3. **Local quality checks:** combine existing tag and length validation with
   whitespace, punctuation and missing-translation checks. Show concise findings
   beside the current dialogue with navigation to affected entries. Checks should
   preserve drafts and avoid changing the user's active resource tab.
4. **Style review:** add an explicit review operation for the existing translation.
   Input includes source text, current target text, source/target languages,
   character description and speaking style, relevant glossary terms, and bounded
   adjacent context. Return separate proposed edits with reasons and a diff. The
   user accepts individual changes; writes use EditService with the revision
   reviewed by the model. A stale proposal cannot overwrite a newer translation.
   AI review runs on explicit request with a selected provider and scope; it does
   not issue paid requests on every keystroke. The current AI translation action
   retranslates source text and is not a style-review operation.
5. **Reviewer workflow:** build on existing assignments, filters and review states.
   Provide a clear queue and an action that saves the review state then advances
   to the next eligible dialogue. Reuse the current workflow and status contracts
   rather than adding a parallel set of review statuses.

These five items are design recommendations, not enabled features. They can be
implemented independently while sharing current authorization, edit validation,
history, conflict handling and localization contracts.
