# TAISHO x ALICE indexed EPA and caption support

GPL-3.0-only. API 2, SDK 2.24.0. Disabled by default.

Enable this engine and vn_pjadv 1.0.0 together with one all_ui profile. Select the Windows directory that holds graphic.dat, archivesyse.dat, archivesysj.dat, archivesysc.dat, archivee.dat, archivej.dat and archivec.dat. The SHA-256 fingerprints identify the tested installation. Where possible, select only the archives needed for the current edit. Use a separate export location.

* Indexed mode-1 EPA images have a fixed 256-entry BGR palette. Keep the original dimensions, full opacity and existing colors. The writer preserves native palette bytes, unchanged indices and the entire file on equivalent edits. New pixels select the lowest matching palette index. New runs use literals. Reopening verifies the requested pixels.
* The GAME.ini form accepts a single CP932 game title up to 63 bytes. This is a conservative writer limit. The icon, quoting and line endings are fixed. Unsupported Polish glyphs fail validation. A caption uses the host dialogue channel for editing. It contains no scene text.
* Episode 2 has three pairs of byte-identical native graphics with duplicate names. The host exposes their distinct archive ordinals. If changing one of these graphics, apply identical edits to both copies. Runtime selection order is unknown. The editor cannot enforce synchronized edits.
* The companion PAC2 transport passes all unselected files through unchanged. No story decoding, voice playback, archive decryption, language switching or runtime testing is included.

Format research used the MIT-licensed [ImageEPA.cs](https://github.com/morkt/GARbro/blob/master/ArcFormats/Pajamas/ImageEPA.cs) by morkt for indexed BGR palette facts and the local GPL-3.0-only vn_pjadv notes for mode-1 packet layout. The implementation is independent. No third-party code or game resources are bundled.
