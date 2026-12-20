# No Sleep For Kaname Date — experimental text subsets

Four manually selected profiles describe observed Steam Windows files for
`en`, `ja`, `zh_CN` and `zh_TW`. Each lists only files containing at least one
plain text value under the conservative numeric-key filter, and pins every
listed source with SHA-256. The profiles contain file names and hashes only,
not game assets or dialogue. Different updates and distributions will not
match unless independently qualified.

These profiles require the `vn_nosleep_msgpack:text` format adapter and the
`vn_unity_container:loose` single-file transport.

The names are language-folder names observed in this installation, not proof
of a particular script or cross-language alignment. User-visible dialogue
coverage and correspondence have not been established. Files omitted from a
profile and unexposed values are not edited. Whether the game reads rebuilt
files or checks additional metadata has not been tested. The profiles are disabled by default. Their adapter and host canonical replacement
validation were independently reviewed and tested on private copies. The guard is
required: without it, a replacement could change hidden values while preserving
visible units. In-game runtime behavior and actual dialogue coverage remain unverified.

### Local cross-language key observation (3 November 2026)

In the examined local edition, the four language folders had 188 matching scene filenames each. Their complete MessagePack key sets matched across the English and other language files, but key ordering differed in some files. The conservative text filter selected different subsets in many pairs. This structural observation is not proof that matching keys have the same dialogue meaning, that the game reads every file, or that automatic language pairing is safe; the profiles remain separate.
