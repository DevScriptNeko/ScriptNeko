# Your Turn To Die · Japanese event source profile

Windows Steam 2067780 · ScriptNeko API 2, SDK 2.25.0 · GPL-3.0-only · disabled by default.

Enable `vn_yttd_mv` and `profile_yttd_ja`. Select the exact installation root with a matching `www` folder, Japanese source language and a separate output directory. Apply only to a disposable copy. This profile is **partial**.

- Japanese base events in 228 plain JSON files. Message lines (401), scrolling text (405) and option labels (102) use separate stable event, page and command keys. Mirrored option labels (402) are rebuilt together. Unchanged areas retain their original bytes. Blank lines remain unedited.
- Source speakers are literal labels from the NameBoxSet command directly preceding a message header at the same indentation. Labels are read locally. Dynamic, ambiguous and masked names, indirect continuation, portraits and inferred roles are not used. Preserve inline controls and avoid line breaks inside a unit.
- Three loose PNGs only. These are the window skin, loading graphic and icon. The remaining 3,926 RPGMVP files have RPGMV headers and the project explicitly enables image encryption. No decryption, key access or support for protected files.
- No edits to game scripts, plug-in commands, database UI, loose translation reference TXT/CSV files, audio, bonus content or compiled English language data. English is handled separately by the game's translation extension. The profile does not modify the language selection or switch it to the edited base. Font coverage, in-game layout, startup and runtime behavior are untested.
- Only a rights holder or authorized party may distribute game material or translations where permission is required. Review publisher terms and source rights before public distribution. This implementation supplies no game files, dialogue, scripts, artwork or keys.

### References

The independent event parser was developed from observed local JSON structures. Background references include [DK-Doctor's RPG Maker format notes](https://github.com/DKPlugins/DK-Doctor/blob/main/docs/rpgmaker-format-spec.md) (MIT repository), the [RPG Maker MV deployment documentation](https://rpgmakerofficial.com/product/MV_Help/page/01_11_04.html) and the [Custom Translation Engine guide](https://vgperson.com/posts.php?p=cteguide). No third-party implementation was copied or executed. Publication review should consider [Polish copyright law](https://eli.gov.pl/eli/DU/2025/24) and [Directive 2009/24/EC](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32009L0024). The ability to inspect a lawfully acquired copy does not establish a right to distribute game assets or a translated edition.
