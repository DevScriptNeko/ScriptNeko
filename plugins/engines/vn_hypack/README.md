# Strict HyPack raw archives

Independent GPL-3.0-only plugin, disabled by default. Requires Plugin API2 and
SDK2.20. Select `{"variant":"hypack-300-raw-crc16-v1"}` explicitly.

Only HyPack version0x300 with the known48-byte directory, exact two-byte CRC
footer and checksum flag1 is admitted. Raw method0 members have equal stored
and unpacked sizes. Methods1/2 are preserved opaquely and are never exposed or
decompressed. Method3, other methods/versions, aliases, overlaps, nonportable
CP932 names, unknown name padding/trailing fields and invalid checksums refuse.
Standard raster editing uses the public SDK adapter; profiles select qualified
PNG members separately. No script/font/runtime or transformation code exists.

Inspect streams the complete archive for SHA256/footer CRC and raw members for
their CRC/SHA. A bounded private weak registry keeps immutable canonical
primitive facts. Reads check fresh literal metadata and the selected raw body;
rebuilds revalidate whole-source integrity before and after transport. Eviction
requires fresh full validation. Streams must remain stable during an operation;
there is no stat-only integrity shortcut. Callbacks may move cursors or mutate
caller mappings/public snapshots without redirecting captured plans.

Empty/equal exports preserve every original byte. Changed exports keep the
complete old archive (including old directory/footer) as an unused gap, append
aligned replacements and a new directory, update known offsets/sizes/member
CRC fields, and recalculate the final archive CRC. Names/order/timestamps and
unselected payload/record bytes remain exact. Outputs must be separate empty
streams; source/output/replacement filesystem aliases are rejected.

Structural facts were independently reviewed in morkt/GARbro commit
`b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0`, specifically
[Hypatia ArcKogado.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Hypatia/ArcKogado.cs)
and [Crc16.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Crc16.cs).
Those source files carry MIT notices (morkt2014–2018 and2018 respectively);
the repository license credits morkt2014–2020. No upstream implementation,
lookup table or game resource is included. The reflected CRC is independently
derived through byte/word reflection and stdlib `binascii.crc_hqx`.

Native format/no-op/preservation checks do not establish game runtime, loader,
font or complete localization acceptance. Optional profiles are separate.
