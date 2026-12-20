# Narcissu 1st & 2nd: native text and lossless image editing

The two native recipes cover the reviewed Windows installation associated with Steam app264380. Enable `vn_ponscripter`1.6.0 or later. Use `vn_narcissu_native`1.3.2 or later for English profile3.1.2. Japanese profile3.1.1 retains its original provider requirement of1.3.1 or later. Host SDK2.25.1 is required. Choose the English or Japanese source recipe and provide the exact game root; all five source files must match their SHA-256 pins. Store/depot authenticity has not been independently certified.

## Verified content

| Content | Scope |
|---|---|
| English main script |10,548 editable spans, including219 reviewed UI/menu/calendar spans |
| Japanese main script |7,431 editable spans, including the same219 shared UI/menu/calendar spans |
| Timed subtitles |73 spans across the two authored subtitle files; timing, layers and style controls remain intact |
| Raster images |All664 discovered game raster resources:336JPEG,184PNG and144BMP, including the loose cursor |
| Source speakers |No certified character associations; public speaker metadata is empty |

The main-script recipes retain the original source-branch intervals. Shared UI and subtitle files can contain other authored source-language text. Existing language/mode selection is preserved; no new game language option is added. Native `csel` routing labels, commands, font/control syntax and unknown fields remain fixed. The English profile synchronizes all thirty-two exact source-pinned layout measurements with their matching visible lines. The final footnote derives its measurement from nine corresponding fragments. Its original measurement/visible-source difference is preserved until that fragment is edited and restored on a byte-exact source revert.

## Image behavior

Native dimensions stay fixed. An unchanged image is returned byte-for-byte. Edited JPEG/BMP members become lossless PNG payloads at their original resource paths, as supported by the exact engine's memory-magic image loader. There is no original-palette restriction or silent lossy recompression.

Edited native PNGs use the SDK's metadata-preserving writer. Supported known and safe ancillary records are retained; representation-dependent or unsafe-to-copy records follow PNG format rules. JPEG APP/EXIF/ICC/Photoshop records and BMP header envelopes are not asserted unchanged or fully transcoded into the new PNG. The qualified native loader does not apply EXIF-orientation or ICC color transformations; all305 observed EXIF orientations are1. Original game files stay unchanged, and original image/envelope bytes remain in the append-only archive baselines. This is not a promise about unrelated color-managed viewers or future engine builds.

## Safety and limits

The profiles bind `0.utf`, two NSA archives, the loose cursor and an exact read-only `narci2.exe` witness. The engine is never modified or executed by the provider. Native export updates reviewed text/offset/length fields and preserves other archive resources, including audio, fonts and auxiliary files. The two unreferenced CFB `Thumbs.db` files are preserved as cache sidecars, not admitted as additional game art. The empty user configuration and standalone documentation/platform files remain outside export.

The voice wrapper controls volume and audio logging. Filenames and mixer channels do not prove character identities, so the provider retains admitted cue metadata privately and supplies no inferred character-list entries. Do not count audio categories as native speaker support.

Game runtime, new glyph coverage, font/layout acceptance, custom save-state overrides and playthroughs are not certified. The standalone MPEG opening contains burned-in Japanese text and credits outside the native raster and subtitle projection. The profile retains the existing optional subtitle paths. Tests used native parsers and the normal SDK workflow without launching the game or its engine. Source/export preparation has explicit aggregate UTF-8 limits:16MiB per script including derived measurements,64KiB per subtitle file.

The two legacy recipes are retained unchanged. Their earlier audio-prefix groupings do not establish certified character objects, and their native lossy raster encoders have narrower edit limits. Use the native recipes for the verified behavior above.

## License and provenance

ScriptNeko original implementation is GPL-3.0-only; see LICENSE and PROVENANCE.json in the provider. No original game code, dialogue, artwork, fonts, keys or executables are included. This license does not grant rights to redistribute game content or publish a translation.

Format/loader facts were reviewed against the primary [Ponscripter repository at pinned commit4f887b86be6dc3e232a20a0527d6264924641bdb](https://github.com/sekaiproject/ponscripter-fork/tree/4f887b86be6dc3e232a20a0527d6264924641bdb) and inert metadata from the exact local engine. Its engine sources have GPL2-or-later notices; the referenced SDL_image sources use the Zlib license. No external implementation was copied or executed. No DRM, activation or license check is changed; no unconditional legal-compliance guarantee is made.
