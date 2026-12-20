# Christmas Tina — contextual UI text subset

Experimental disabled profiles for the exact local `ChristmasTina_Data/resources.assets` SHA-256 `f4d1b29fe7df374b3b844ee6e3be7748318323e5fd1cba4b174c5cf841e3dfac`. Choose EN, JA, simplified Chinese, or traditional Chinese manually. Exact source fingerprint is shared by the four recipes; automatic detection cannot choose a language.

Each profile selects three explicit TextAssets: chapter names, soundtrack titles and system text. Only single-line `msgstr` values without suspected controls are editable; keys and all other bytes remain untouched. This is not full game dialogue, not a generic PO importer, and does not cover images, story, multiline values, markup, or all interface text. Game runtime, resource dependency acceptance and font rendering have not been verified.

Use the separately enabled staged `vn_unity_tina_context` format and `vn_unity_container:serialized` transport, after independent review and integration. Local paths, game resources, original text, executables and keys are not packaged. Source fingerprint does not confer distribution rights. No game was executed or modified; no legal guarantee is made.
