# fault - milestone two side:above — selected scenario dialogue

Experimental data-only profile, disabled by default. Enable this profile and a separately installed `vn_renpy_container` 1.8.0 provider that supplies the exact codec contracts and variant in `profiles.json`. Later provider versions are compatible only if they retain those contracts.

The SHA-pinned `game/archive.rpa` selects 2 explicitly named scenario members and 3960 editable literal units in the observed build. Other scripts, translated interface text, graphics, audio and unsupported shapes remain outside this scope. No original game assets, dialogue, executables or keys are supplied.

All 2 selected members passed byte-exact no-op and one generated literal edit with a fresh parse. An ordinary filesystem host imported all selected members, rebuilt one edited scenario, freshly imported all selected editable units, preserved the original archive body and other member metadata, and reconstructed the output from a delta. No game was launched. Runtime loader acceptance, external integrity checks and font coverage remain unverified; use a backup and do not claim a complete or functional game patch without further evidence.

The game runtime contains a 6.99.13 version string; comparison with the official SDK indicates that release family but does not establish an exact build or prove the active runtime. The selected codec label records this local observation, not a verified engine build.
