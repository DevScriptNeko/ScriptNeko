# Project text references and mentions

`static/text-references.js` owns the shared project-scoped `@` and `$` picker.
The public TypeScript contract is [`text-references.d.ts`](../text-references.d.ts).
Task composers, dialogue comments and graphics comments use this same owner.
Existing dialogue `#` rendering/navigation remains with its existing controller.

## Graphics identity

A stored reference is `$` followed by the complete canonical lowercase 32-hex
graphics ID. Names are display labels obtained through the authenticated project
API; they never replace IDs in stored comments, descriptions or replies. There
are no short IDs or aliases. Rendering uses DOM `textContent` and text nodes,
so names and comments cannot introduce HTML.

The token requires a left boundary outside Unicode letters/numbers, `_`, `$`
and backslash; its right boundary excludes ASCII letters/numbers and `_`.
Inline backtick code spans and fenced examples remain literal. Fences start
at a line beginning with at most three ASCII spaces followed by at least three
backticks or tildes; closing fences use the same marker, at least the opening
length and only ASCII spaces/tabs after it. Lines are CRLF, CR or LF. An
unclosed fence extends through EOF. Inline spans use matching backtick run
lengths outside fenced segments. Odd preceding backslashes escape an inline
opener; a backslash inside code does not escape its closer. Indented blocks
and other Markdown syntax are not interpreted.

`graphicTokens(text)` and the portable project importer use the same fixture
vectors in `tests/fixtures/graphic_reference_tokens.json`. Import rewrites only
recognized graph IDs through the package identity map. Unknown references and
code examples retain their original text.

## Shared UI owner

```js
const references = ScriptNekoTextReferences.create({
    document, window, projectId, api,
    enabled: () => graphicsEnabled,
    users: () => projectMembers,
    t: (key, values) => I18N.t(key, values)
});
const composer = references.mountComposer({container: tools, input: textarea});
const unbind = references.bind(commentsList);
body.textContent = savedComment;
void references.enhance(body, {current: () => viewStillCurrent()});
```

Call `enhance` for each individual post body, not its list, author, heading or
whole workspace. The controller remembers these bodies and their current-view
guards for feature reactivation. Detached/obsolete bodies are pruned. This also
prevents a code fence in one comment affecting another comment.

The picker supports buttons, typing `@`/`$`, search, arrow keys, Enter, Escape
and IME composition. Graphic suggestions are debounced, bounded and cancel
obsolete reads. Render lookups from one microtask are batched/deduplicated into
at most 50 IDs per request with at most two concurrent reads. No names are
stored in a persistent or TTL cache. Every normal link click performs a fresh
authorization lookup before navigation; stale navigation cannot override a
newer click or route change. Modified clicks use the authenticated target page.

Use `composer.close()`/`references.close()` on suspension, release `unbind` and
`composer.dispose()` with their DOM owner, and `references.dispose()` when the
controller is destroyed. `createEditor({document, window, users})` is the host
helper that reads the protected editor bootstrap and follows the graphics
feature switch. It hides graphic suggestions for guests or disabled projects.

## API and notifications

`GET /api/v1/projects/{project_id}/graphics/references` accepts either:

- `ids=id1,id2` — 1–50 unique full IDs, preserving requested order;
- `q=text&limit=10` — search up to 200 characters, limit 1–50.

The DTO is `{success, project_id, references: [{id, name, archived}], has_more}`.
The endpoint is name-only, `Cache-Control: no-store`, and checks the current
signed-in account, active project membership and enabled module before reading.
Foreign, missing and purged IDs are omitted. Search excludes archived assets;
exact lookups can resolve archived evidence. Unknown/repeated parameters,
mixed lookup/search parameters and invalid identities are rejected.

Mentions insert `@username`, `@"quoted username"` or `@all`. Existing domain
mention parsing, recipient authorization, notification commits and operation
receipts remain authoritative. The UI does not send notifications itself.

Targeted checks: `test_graphic_references.py`,
`test_graphic_reference_tokens.cjs`, and
`playwright.text-references.config.cjs` (synthetic temporary installation).
