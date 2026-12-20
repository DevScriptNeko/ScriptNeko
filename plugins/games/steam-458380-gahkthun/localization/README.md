# Gahkthun of the Golden Lightning

Select the English Steam release (app 458380). Enable vn_liar_plain 1.8.0 and
profile_gahkthun_localization 1.10.0. Choose the manual recipe ending in
“auxiliary PSD layers” and import scr.xfl and the thirteen graphics archives.
Older recipes keep their own selection and patch compatibility.

The extended recipe covers 24,353 fields and 8,775 confirmed speaker links.
An additional 97 continuations show a reference to their signed source line.
This is context only. Unlabelled text remains anonymous. Keep control sequences.

The 7,724 images include WCG images, LWG collections, transition masks and six
PSD files. Preserve dimensions. Masks require opaque grayscale. The four
additional PSD sources expose 28 layers, including the 25 layers of one file.
Their use at runtime is unknown. Editing a layer preserves the separate
flattened preview. Prefer the corresponding WCG for visible art. Timing data,
a shadowed fallback BMP and an external preview catalogue remain unchanged.
The two MPEG files are separate movie inputs. Native export and reimport were
tested without running the game. Installer support for 1.10 has not been tested.

## Earlier recipes and format references


Exact Windows Steam app 458380 profile for the English game. Enable the separate `vn_liar_plain` provider, enable this profile and select the directory containing `scr.xfl` and the thirteen graphics archives. No original game assets are included.

The 130 scenario members provide 23,132 editable TXT messages and TXA continuations. 8,694 units carry the speaker label supplied by the corresponding TXT instruction. CP932 and literal paired control markers are enforced. WCG images and WCG layers inside LWG bundles keep their native dimensions, layer metadata and alpha.

Every admitted image was decoded from its native source. All thirteen graphics archives passed representative native WCG pixel edits. The host imported all script members and the complete qualified subset of `grps.xfl`. A no-edit export matched both original SHA-256 values. The mixed export contained an attributed script edit, a WCG pixel edit and an LWG layer edit, all verified by fresh native reads.

The 4,097-entry palette in `grpo_bu0.xfl/3215.wcg` uses the separately selected 4,096-entry threshold variant. Full independent RGBA comparison, native pixel edits and SDK mixed export/readback passed; the other 898 archive members stayed byte-identical. This brings admitted graphics to 7,669 files and 8,622 views. A mixed test changed an attributed message in each of 111 nonempty scenario members and the additional image, with exact two-source no-op export and unchanged original hashes.

The boundary distinction was checked against [arc_unpacker](https://github.com/vn-tools/arc_unpacker/blob/456834ecf2e5686813802c37efd829310485c57d/src/dec/liar_soft/cg_decompress.cc) (GPL-3.0-or-later) and [GARbro](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Liar/ImageWCG.cs) (MIT). Format facts were used for an independent implementation; no foreign code or game assets were incorporated. The old threshold remains a separate unchanged variant.

Other control-bearing records, auxiliary graphics formats, audio/video, fonts and in-game behavior are outside the verified scope.

[Steam edition](https://store.steampowered.com/app/458380/)
