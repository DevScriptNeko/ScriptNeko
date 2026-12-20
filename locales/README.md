# UI language files

Copy an existing file to this directory, name it using its language tag and
edit its metadata and `messages`. Do not edit JavaScript to add a language.
The application discovers files whenever Settings opens, the language selector
receives focus, a page loads or `/api/v1/localization` is read. No server restart
is needed. Native overlay uses the same catalog.

A partial German language file named `de.json` can be as small as:

```json
{
  "schema_version": 1,
  "language": "de",
  "name": "German",
  "native_name": "Deutsch",
  "direction": "ltr",
  "messages": {
    "v3.projects.heading": "Projekte",
    "v3.projects.filesCount": "{done} / {total} Dateien"
  }
}
```

Missing or empty translations use `en.json`; existing English keys and named
parameters such as `{done}` must remain unchanged. Preserve every parameter in
each translated message. New application text must first add an English key.
Use semantic names, not hashes or the original sentence as an identifier.

UTF-8 JSON is the single runtime format for browser, Python and plugin UI.
It does not require compiling `.po`/`.mo` files or executing contributed code.
The schema is [`locale-v1.schema.json`](../schemas/locale-v1.schema.json).
Supported tags are `en`, `pl`, `ko`, `pt-BR`, `zh-Hant`, `zh-Hant-TW` and the
same language/script/region structure. Use `rtl` for right-to-left languages.
Each file must match its `language`, be at most 2 MiB and remain in this directory.
Duplicate properties, unsafe paths, unexpected keys, unsupported values and
parameter mismatches are rejected; Settings reports invalid file names.

Run `python tools/check_locales.py` before submitting a translation. Complete
API/lifecycle/plugin instructions: [`docs/v3/LOCALIZATION.md`](../docs/v3/LOCALIZATION.md).

The current catalog contains 50 interface languages, including English, Polish
and Korean, with 4,004 message keys each at the 27 October 2026 checkpoint.
Key coverage is a structural check, not a guarantee of linguistic quality.
New or community packs may be partial and use English fallback. Do not copy
English strings into a partial language simply to equalise file lengths;
preserve genuine translations and omit unfinished ones.

The checker reports actual host coverage, missing runtime references and
confirmed unused keys. It follows static maps and translation wrappers and
preserves dynamically selected keys with source evidence. Generate a full usage
report with `python tools/check_locales.py --output .artifacts/locale-usage/current.json`.
See the reviewed cleanup ledger [`LOCALE_USAGE_AUDIT.json`](../docs/v3/LOCALE_USAGE_AUDIT.json).
