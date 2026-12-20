# FLOWERS hiver: native English dialogue and graphics

Enable `vn_innocent_grey` and `vn_flowers_msk`. This exact-source Windows Steam
recipe exposes 11,022 scenario units, 5,140 native speaker associations and
3,314 images across script.iga, bgimage.iga, fgimage.iga and system.iga.

The installed scope includes all BMP/PNG and one 1280 × 720 u8 region-ID map.
The map palette is only a reversible editor view of IDs 0–11; it does not name
or predict the meaning of those interaction regions. Other IDs and colors
are rejected. Native geometry was proven by inert inspection of Script.dll.

Four-source native no-ops are byte-identical. Combined dialogue/BMP/PNG edits
cover all five raster source families. A second full SDK test changed a
source-linked dialogue and the region map, then freshly verified both in the
rebuilt IGA archives and retained all other System members exactly.

Audio/video archives contain only OGG/MPG. Fonts, gameplay, translated layout
and interaction behavior were not executed or certified. No game code, fonts
or assets are included. Original plugin/profile implementation is GPL-3.0-only.
