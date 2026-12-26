# Add a language to a Ren’Py game

This experimental download keeps the game’s original script and adds a
language selector to Preferences. It works with supported loose base scripts
from **Ren’Py 7.4.1.1270** and **8.0.3.22090809**. Use a copy of the exact
edition you translated.

1. As a local administrator, scan the installed game through the experimental
   detector. If Steam offers a dedicated compiled profile, use the local
   folder option for this export. Choose the **base script** when the game
   also has translation folders, even if a folder lists your source language
   but contains only blank templates. Use the same target language throughout
   the project.
2. Translate a line or choice in the editor. Give identical source strings the
   same translation everywhere. An untranslated repeat also blocks export.
3. Open **Download → Game files (original format)**. Once the files are ready,
   select **Add a language in Ren’Py (.zip)**. Choose this separate download
   alone. The regular bundle contains replacements for original files.
4. Close the game. Extract the language ZIP next to its executable in a clean
   copy. Stop if your archive manager asks to overwrite anything.
5. In **Preferences**, select the added language. Choose **Original** to switch
   back. Check dialogue, menu choices, fonts and the positions of the buttons
   before you share an add-on. The selector displays the locale tag if a safe
   display name is unavailable.

For Polish, the only files added are `game/scriptneko_language.rpy` and
`game/tl/scriptneko_pl/scriptneko_strings.rpy`. To uninstall, select Original,
close the game and remove these two files and any same-named `.rpyc` caches
created for them. Keep all other files. Only one ScriptNeko add-on can be
installed at a time.

## What this covers

The export uses Ren’Py’s native global string lookup. The engine can also
match identical text outside the edited dialogue, including interface text.
Context tags such as `{#door}` are retained. The check for conflicting repeated
translations covers literals recognized by the source codec. It cannot
enumerate dynamic strings, arbitrary Python, or every string a game can
display. Lines outside the table normally fall back to the original script.

The ZIP contains **both original and translated text** for each changed
string, plus a small fixed screen script. Only distribute text you have
permission to share. Review any third-party script before installing it.

The selector requires a standard `screen preferences()` in `game/screens.rpy`.
Names or controls from an individual game can still overlap the selector.
No automatic game launch, font replacement, interface reshaping, artwork
conversion or executable modification is performed. Support for other
versions, packed archives, dedicated compiled profiles, edits to a secondary
language track, and edits mixing text with graphics is outside this variant.
Unpaired compiled files block export except for the exact reviewed
animation-only module of Steam app 1513120. Source/compiled siblings are
treated as loose scripts with their caches. A changed installation, an
existing add-on, unsupported controls or an ambiguous repeated line stops
the operation without a partial download.

This button can appear for a candidate that subsequently fails validation.
For a different version or a dedicated profile, use the normal export only
if replacing that edition’s files is intended.

## Upstream references

The [official translation guide](https://www.renpy.org/doc/html/translation.html#menu-and-string-translations)
describes global string lookup, fallback for dialogue, and context tags.
The [Language action](https://www.renpy.org/doc/html/screen_actions.html#Language)
selects a translation or restores the default language.

The reviewed Ren’Py engine files have MIT license headers. ScriptNeko
generates its own template. No engine implementation or game assets are
bundled with the feature.

| Ren’Py release | Pinned upstream sources | Checks |
|---|---|---|
| 7.4.1.1270 | [cea83dd5cbdde2ee64c993f34900d8fa0d386cd9](https://github.com/renpy/renpy/tree/cea83dd5cbdde2ee64c993f34900d8fa0d386cd9/renpy) | [Official SDK](https://www.renpy.org/release/7.4.1) integration and a separate, read-only source trial on Steam app 1513120 |
| 8.0.3.22090809 | [23e313d5e0376c9a1b13ae6beb7861368f8acc5b](https://github.com/renpy/renpy/tree/23e313d5e0376c9a1b13ae6beb7861368f8acc5b/renpy) | [Official SDK](https://www.renpy.org/release/8.0.3) integration with synthetic data |

For each tree, see `parser.py` for old/new expressions, `translation/__init__.py`
for fallback, `character.py` and `substitutions.py` for dialogue,
`display/core.py` and `display/screen.py` for interaction and transient screens,
`common/00action_other.rpy` for language changes and `script.py` for loose
script discovery. The application validates data and reads the resulting ZIP
back through its own static codec.

The two folder import regressions in `tests/test_renpy_language_api.py`
pin the bytes of both files tested with each standalone SDK. In an isolated
engine test, a minimal Preferences screen and those two files produced
two selectable language buttons. Invoking the actual Ren’Py actions switched
from the original to Polish and back twice. Checks covered repeated text,
substitutions, choices, fallback and dismissal. The SDKs received only synthetic
inputs. No game or demo was launched. Actual placement, glyph rendering
and interaction with a specific game’s own menu remain unverified.
