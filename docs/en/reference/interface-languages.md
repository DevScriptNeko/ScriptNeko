# Interface languages and appearance

[Manual index](../README.md) · [Settings](../administration/settings.md) · [First setup](../getting-started/installation.md)

ScriptNeko includes 50 interface languages. Choose one in the first-run browser
wizard, **Global settings → General**, or your account menu. Names appear in
their own language in the selector.

## Language choices

### Switch back to English

1. On **Projects**, open your initials in the top bar. Find the language selector. The choices use their native names even when the menus are unfamiliar.
2. Choose **English** to match the screenshots. Check the headings on the page. They change immediately. To switch back, choose your language from the same list.
3. You can also open **Global settings → General → Interface language**. The language changes as soon as you select it. No administrator save or server restart is needed.

This choice is stored in this browser. You may need to repeat it on a second device or in a private window. If you want to translate the game itself, check the [project language pair](../administration/settings.md#project-settings) instead.

| Language | Native name | Catalog code |
| --- | --- | --- |
| Amharic | አማርኛ | `am` |
| Arabic | العربية | `ar` |
| Azerbaijani | Azərbaycanca | `az` |
| Bengali | বাংলা | `bn` |
| Burmese | မြန်မာ | `my` |
| Chinese (Simplified) | 简体中文 | `zh-Hans` |
| Czech | Čeština | `cs` |
| Dutch | Nederlands | `nl` |
| English | English | `en` |
| French | Français | `fr` |
| German | Deutsch | `de` |
| Greek | Ελληνικά | `el` |
| Gujarati | ગુજરાતી | `gu` |
| Hausa | Hausa | `ha` |
| Hebrew | עברית | `he` |
| Hindi | हिन्दी | `hi` |
| Hungarian | Magyar | `hu` |
| Indonesian | Bahasa Indonesia | `id` |
| Italian | Italiano | `it` |
| Japanese | 日本語 | `ja` |
| Javanese | Basa Jawa | `jv` |
| Kannada | ಕನ್ನಡ | `kn` |
| Korean | 한국어 | `ko` |
| Malayalam | മലയാളം | `ml` |
| Marathi | मराठी | `mr` |
| Nepali | नेपाली | `ne` |
| Nigerian Pidgin | Naijá | `pcm` |
| Pashto | پښتو | `ps` |
| Persian | فارسی | `fa` |
| Polish | Polski | `pl` |
| Portuguese | Português | `pt` |
| Punjabi (Shahmukhi) | پنجابی | `pa-Arab` |
| Romanian | Română | `ro` |
| Russian | Русский | `ru` |
| Sindhi | سنڌي | `sd` |
| Sinhala | සිංහල | `si` |
| Spanish | Español | `es` |
| Sundanese | Basa Sunda | `su` |
| Swahili | Kiswahili | `sw` |
| Swedish | Svenska | `sv` |
| Tagalog | Tagalog | `tl` |
| Tamil | தமிழ் | `ta` |
| Telugu | తెలుగు | `te` |
| Thai | ไทย | `th` |
| Turkish | Türkçe | `tr` |
| Ukrainian | Українська | `uk` |
| Urdu | اردو | `ur` |
| Uzbek | O‘zbekcha | `uz` |
| Vietnamese | Tiếng Việt | `vi` |
| Yoruba | Yorùbá | `yo` |

Arabic, Hebrew, Persian, Urdu, Shahmukhi Punjabi, Pashto and Sindhi use
right-to-left interface direction. Identifiers, filenames and mixed-language
project text retain their own content; changing UI direction does not rewrite
imported files.

## UI language is separate from project language

| Choice | Changes |
| --- | --- |
| Interface language | Menus, buttons, messages and applicable layout direction in this browser |
| Project source/target languages | Translation instructions, graphics localization and delivery context |
| Provider/model | Which configured AI service receives an approved request |
| Spellcheck dictionary | Which spelling rules are available for editing |
| File recipe/encoding | How imported fields and original file bytes are read and rebuilt |

Changing the interface does not translate a project, select a model or enable
paid AI. Project language options use their separate translation-language
catalogue; they are not limited to these 50 UI choices.

If an interface message has no translation in your chosen language, ScriptNeko
uses its English text. For example, some native graphics preview controls
have English and Polish labels only. Plugins can supply their own translations.
Changing the project’s target language does not change these labels. If you see
missing glyph boxes, check script-font availability on the device running the
browser. Changing server fonts alone does not repair a remote browser's fonts.

## Six palettes

The light/dark toggle changes your view. Saving a theme under **Global settings → Appearance** changes the shared design for everyone. Administrators can [preview, transfer and restore a theme](../administration/settings.md#appearance).

Choose **Sakura**, **Ocean**, **Forest**, **Amber**, **Rose** or **Graphite** in
the first-run wizard or **Global settings → Appearance**. Each preset supplies
light and dark colors. Changing the preset preserves uploaded sidebar and topbar
decorations; manual color changes become custom settings.

Use appearance export/import to transfer selected colors and decorations.
This transfers presentation settings, not projects, accounts, API keys or a
complete installation backup. A different palette does not change access rules,
project data or model behavior.
