# WORLD END ECONOMiCA episode.02 HD — experimental XML dialogues

Optional, disabled by default. Requires separately enabled `vn_unity_container` and `vn_unity_wee_xml`. Exact source SHA-256 only. Select either EN or JA profile explicitly: they use the same source fingerprint and automatic detection cannot decide the language.

Only qualified plain literals in explicit TextAsset objects are editable. Controls, markup, other languages and unrelated resources are excluded. No automatic alignment between languages is inferred; selected source strings are edited in place. Existing graphics profiles are separate.

No game assets or executable are included. Original encoding declaration is preserved, including the observed UTF-16 declarations inside UTF-8 objects. Byte-level export is tested; the game loader, font coverage and full translation have not been verified. Back up game files before testing.

Full export of the real archive through the ScriptNeko host has not yet completed: archive verification may take a very long time. A direct native rebuild and delta on private copies, and an end-to-end host export on small synthetic data, were tested separately. Those tests do not establish complete real host export or game runtime compatibility.

Source XML character fields identify speakers for 5,825 of 15,908
qualified EN lines and 5,870 of 15,932 qualified JA lines. The combined
English profile is available in the separate graphics profile package.
