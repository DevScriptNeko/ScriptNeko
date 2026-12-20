# Nameless, local English assets

This is an opt-in SDK 2.25 profile for one Windows Steam build of app 337930. Enable both the **Nameless local Unity assets** provider and the matching English game profile. Select the directory containing the game executable, choose English as the source, then export to a separate directory. Keep an unmodified backup. The profile checks SHA-256 for 75 input files. Exported files have new hashes and require a separate profile to import as a new installation.

## English text

There are 5,076 visible spans in 30 English TextAssets. The count includes matching or near-matching base and update tables. Translate both occurrences where applicable. Hard line breaks and page separators stay in place. The editor keeps native keys, quiz answers, timestamps, route references and numeric script ranges outside translation fields.

* 3,420 lines in two copies of the main diary and 704 lines in twenty character journals.
* 378 messages in two tables, 202 choices, 200 quiz questions in two tables, 46 profile fields and 126 interface labels.
* The 704 journal lines use the original English owner names as speaker context. Each book matches its native Property page IDs and an Item notification, plus its charName entry. These labels identify authorship only. No person is inferred from message order, audio, or a route name.

The local files have a script server error prompt and 76 memory ranges. No corresponding local main story text table was identified. Main scene dialogue, scene speakers, online delivery, runtime load order and font coverage remain unverified. No game code or remote service is used.

## Graphics and movies

The editor exposes 1,330 nonempty Texture2D objects and the separate screen selector BMP. Preserve dimensions. The ten zero-sized font texture slots carry no pixels. Revised inline surfaces become uncompressed ARGB32 with rebuilt mip levels where present. Export size and memory requirements can increase. Changed v9 objects append after existing data, retaining their IDs. Source metadata and bounds are checked before rewriting the serialized file and UnityRaw sizes. Unchanged exports preserve every source byte.

Eight MovieTexture resources hold Ogg Theora video and Vorbis audio. They belong to the separate movie preview catalog. With that catalog installed the host can render local previews using FFmpeg. This profile does not edit movies.

## Format research and licensing

The implementation uses the ScriptNeko public SDK and Python standard library. The separate offline inventory and tests used [UnityPy](https://github.com/K0lb3/UnityPy) 1.25.4 as a parser and independent image decoder under its [MIT license](https://github.com/K0lb3/UnityPy/blob/master/LICENSE). No third-party code, game text, image data, executables or movie streams are bundled. The plugin and profile are GPL-3.0-only.
