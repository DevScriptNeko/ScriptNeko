# FLOWERS winter region map

This disabled-by-default image codec handles one exact 1280 × 720 byte-per-pixel
region map in the fingerprinted Windows edition of FLOWERS hiver. The geometry
and native row access were established by inert inspection of that edition's
Script.dll; no DLL or game code is loaded.

The PNG view uses twelve fixed, arbitrary colors for native region IDs 0–11.
These colors are an editing aid, not the appearance or meaning of the regions
in the game. Edits must retain the geometry and use the exact palette. Unknown
IDs, colors and variants are rejected. Empty edits retain the original bytes.

The qualified native test changed an actor-linked dialogue and one region ID
in a four-archive project, then freshly read both from the rebuilt IGA files.
All other System members remained byte-identical. Runtime interaction, fonts
and translated layout were not executed. No game assets are distributed.

Original implementation: GPL-3.0-only. Native layout facts only; no third-party
implementation or game code is incorporated.
