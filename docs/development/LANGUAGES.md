# Translation languages

Source and target languages belong to project configuration: `source_locale`
and `target_locale`. `LanguagePair` is the sole domain representation; its
normalization also applies to wizard drafts and the picker. The default pair
for a new project is `en` → `pl`. The AI-provider step lets users change both
values and search by language name or code. Project Settings → Engine and Format
uses the same selector for both languages. Saving still follows project rules,
including language-pair protection after dialogue import.

Technical, default, custom and preset prompts support exactly two variables:
`[source_language]` and `[target_language]`. Shared `build_request` replaces them
with the request's actual pair codes, such as `ja` and `pt-BR`. An explicit preview
pair overrides project configuration. Stored prompts, dialogues, glossary,
character context and frozen requests are not rewritten. The independent,
mandatory host contract still establishes languages and response format even
when a custom prompt contains no variables.

## Catalog scope

`static/data/translation-languages.json` contains 7,947 entries: 7,920 current
language identifiers in the saved snapshot and 27 common region/script variants.
Its source is [language-subtag-registry](https://github.com/mattcg/language-subtag-registry)
(CC0-1.0), a JSON representation of the [IANA registry](https://www.iana.org/assignments/language-subtag-registry/language-subtag-registry).
The snapshot has `File-Date: 2025-08-25`; the catalog records its date and source
registry SHA-256. Retired entries, collections, private-use ranges and
unknown/multiple/no-language identifiers are not standalone choices. Former
names/codes help find a current entry without creating API aliases.

This shared provider-independent catalog offers language choices. It does not
claim that every model translates every language equally well or represent an
official OpenAI capability list. [OpenAI model documentation](https://developers.openai.com/api/docs/models)
does not publish a complete closed list of text-translation languages. Users
can supply an unlisted variant code, such as `ja-JP`; previously saved,
domain-valid values remain available.

## Browser selector

`static/translation-language-picker.js` mounts on an explicitly marked native
`select`. The library is shared across themes; Neko supplies only HTML/CSS.
`docs/translation-language-picker.d.ts` describes its API and lifecycle.

The catalog is fetched once per page from the application's own server after
wizard or project-setting fields mount. The shared host module is included
once before both controllers; including it on the login page does not fetch the
catalog. Search sends no API/provider requests. Localized and native language
names come from `Intl.DisplayNames`, with English registry fallback. The list
renders 20 results at a time to avoid thousands of DOM options. Its index builds
asynchronously in small chunks and is shared by both fields. The menu uses a
popover layer so wizard containers do not clip it. Keyboard, touch, interface-
language changes, fetch errors and retry are supported. Search text alone does
not change the saved pair; selecting an option emits `change`. `setValue` does
not emit a write when restoring drafts.

Since version 8, wizard drafts store the pair and freezes it in the final command.
Recovering earlier versions preserves user data and requires reviewing current
configuration rather than replaying an old command.

## Updating data

The catalog ships with the release and needs no external runtime server.
Manually obtain `data/json/registry.json` and `data/json/meta.json` from the
referenced package, review its license and run the offline compiler:

```powershell
.venv\Scripts\python.exe tools\build_translation_languages.py --registry <registry.json> --metadata <meta.json>
```

The tool writes deterministic JSON and checks structure, duplicates, core
languages and registry completeness. Updating the catalog changes neither
saved projects nor domain validation. Check the selector and durable-draft
behavior with `pnpm test:wizard:languages` after a change.
