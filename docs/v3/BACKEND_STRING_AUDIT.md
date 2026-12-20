# Python string inventory

**Historical audit snapshot.** The accompanying JSON preserves the files and
source locations recorded by that scan; later source changes can make those
locations stale. It is not a current count of defects or a fresh localization
acceptance run. The command below performs a new explicit inventory and would
replace that generated snapshot; preserve existing evidence before using it.

`BACKEND_STRING_AUDIT.json` records every program Python file read by `tools/audit_python_strings.py`, including files with no findings. The scan covers root adapters, `src`, built-in and example plugins, and developer tools. Installed dependencies, caches, test fixtures and temporary artifacts are deliberately excluded. Run it with the V3 interpreter to regenerate exact file and line references:

```powershell
.venv/Scripts/python.exe tools/audit_python_strings.py
```

The AST inventory classifies **candidates**, not confirmed localization defects. Its `api_diagnostic` category includes validation errors and configuration/migration exceptions that may never reach a UI. Static strings and formatted strings are counted; dynamic messages already returned by a translator, provider or another exception are not mistaken for hardcoded labels. The scanner does not parse HTML or JavaScript; the main localization audit handles those separately.

## Localization boundaries

- Visible application labels, native overlay controls, buttons, field hints and confirmation dialogs belong to language catalogs. Native views should consume the same English fallback and selected UI locale as the web application.
- A service's stable error **code** is the protocol contract. User interfaces should render localized guidance for that code or an explicit message key, preserving an English diagnostic separately when it is necessary for troubleshooting. For example, the new cover controller maps `conflict` to review/reload guidance and uncertain acknowledgment to retrying the same immutable command; it never renders a raw private exception message.
- Machine codes, SQL/schema identifiers, HTTP paths, provider IDs, parser names, colors, filenames, revisions and operation IDs stay unchanged. Translating them would break integrations.
- Operator diagnostics, developer CLI help and migration evidence are English by design. Their literal text is not evidence of a broken language switch. A future localized CLI must retain stable flags and machine-readable report fields.
- Project names, speaker names, translation text, glossary content, task posts, user-authored prompts and provider response/log content are user data. They must never be passed through the UI catalog or automatically translated.

At that checkpoint, the high-impact finding was a Polish-only native Tk surface and controllers receiving literal status strings. Catalog-backed native controls resolve that class. The remaining largest set is backend diagnostics. Existing frontend views that display `result.error` or `error.message` need either the host's diagnostic localization boundary or a purpose-specific code-to-guidance mapping; inserting a catalog into `i18n.js` alone cannot resolve those messages.
