# Symphonic Rain raw graphics

Optional disabled GPL-3.0-only data profile. Enable the separately provided
`vn_hypack` **1.0.0** engine. Plugin API 2 and SDK 2.20 or later are required.

The supplied Windows Steam app 629650, depot 629651, build 16701741 selection
contains **1460 PNG images across 37 archives**, with no dialogue. These are
ordinary raw method-zero PNG members of version 0x300 HyPack archives. Full
source SHA-256 binds the edition and every PNG rule was enumerated against the
native directory. Compressed text/BMP, audio, scenarios and other archives stay
outside selection. No compression parser, transformed payload, font or game
runtime code is provided. Version 0x301 archives are not admitted by the engine.

Enable the engine/profile, select the exact edition root, and import graphics.
Edit the offered PNG views without resizing and export to a separate directory.
Keep the source fingerprints intact; another edition needs new qualification.

All selected images passed full decode and byte-exact empty/equal image export.
Every selected archive passed whole-file and raw-member CRC checks, native
empty/equal no-op and representative pixel edit/reparse. Changed output keeps
the old body, directory and footer as an unused gap, appends changed raw data
and a new directory, preserves unselected records/bytes, and updates the known
offset, size and checksum fields. Original files are never modified in place.

One selected Game.pak image passed actual public-host import, no-op, pixel
export/reimport and shared-delta application. Large sources were verified
through native codecs and digest sinks; no whole-gallery host or game-runtime
test is claimed. Runtime, loader, font and complete localization acceptance
remain unverified.

This package contains only five descriptor/notice files. It includes no Python
entrypoint, binary, game resource, private path, key or runtime dependency.
