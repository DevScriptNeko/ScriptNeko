# Spirit Hunter: Death Mark II

Exact Windows sources associated with Steam app 2080800. This optional recipe exposes 20,077 English TextData values. It assigns native source aliases only for keys referenced by verified dialogue commands whose alias matches the official cast. This assignment is inferred from native dialogue IDs and cast metadata.

The recipe also exposes 2,348 qualified raw, BC1, BC3 and BC7 textures. Streamed replacements preserve the original resource prefix and append new payloads. BC1 and BC3 retain the original block palettes. BC7 accepts exactly reusable blocks or supported two-color blocks.

All 1,648 selected native files were byte-identical on no-op. A combined host edit changed a named line plus raw, BC3 and BC7 graphics and recovered them in a fresh read. A separate native test edited a streamed BC1 palette selector and recovered the exact pixel. Other sources and Addressables runtime integrity remain outside the recipe. No original assets are included.

- [Experience cast reference](https://shinigami.jp/)


Version 1.1 adds six large standalone single-mip BC7 atlas textures. Tile
views preserve the original atlas dimensions, compression family, alpha,
and Sprite associations. The editor writes only representable exact
changes. Enable Unity provider 1.46 or newer. The 1.0 recipe stays
available for historical workspaces.

The installed [Addressables 1.21.12 local-file provider](https://github.com/needle-mirror/com.unity.addressables/blob/1.21.12/Runtime/ResourceManager/ResourceProviders/AssetBundleProvider.cs)
loads these sources with the original zero CRC and no custom web request.
No catalog, CRC option, runtime file or cache setting is edited. Runtime
testing and target-font coverage remain outside this qualification.

The expanded recipe also includes 112 loose positive Texture2D records
and the two textures in the text database bundle. One owner rebuilds the
database texts and textures together, retaining the original paired
scenario file. The all-install census excludes 15 empty Texture2D records
and does not infer supported editing for other image-bearing Unity classes.

Version 1.2 uses the selected project source language to choose English
or Japanese in a single profile. Both native tables retain identical keys
and verified character links. Editing one language preserves the other
table and the paired scenario file.

Version 1.3 also exposes five nonempty effect messages in the selected
source locale. Original message IDs and the unused locale remain intact.
It adds 1,131 source speaker labels from explicit, immediately adjacent
scenario title commands. Existing speaker labels keep their identities.

Version 1.4 adds the two loose StreamingAssets PNG files. Enable the loose raster provider. Both images and authored speaker labels were verified through a mixed project export and reimport in English and Japanese. The in-game use of these PNG files remains unverified.

Version 1.5 associates 168 additional speech entries with the existing native player alias. These entries have an immediately adjacent, uniquely referenced title that resolves the player leader's full name. The editable text, source identifiers, original name tag, and other-language table stay intact.

Version 1.6 also keeps 55 previously unassigned reused speech keys. Each native speech occurrence has the same directly adjacent authored title and the key has no other reference in the scenario. This includes four reused keys titled with the original player-name control.

Version 1.7 links 652 additional continuations. The first line has a previously confirmed speaker and an exactly matching adjacent source title. The following lines share the identifier stem, advance by one ordinal at each step, and are separated only by the native key wait. A key must have the same authoring witness at all its references.

Version 1.8 links 52 additional speech keys where the original title continues across verified wait, display timing or audio commands. It requires the same identifier stem and forward ordinal throughout the title span, with the same actor witness at every reference. The installed read-skip route advances one command like normal playback.

Version 1.9 adds 24 bilingual actor links in an exact native scenario. The matched title and actor are supported by the authored IF/ELSE lane or an exact native identifier stem.

Version 1.10 preserves the previous recipes and adds 14 source-confirmed actor links. The shared speech and choice title, blank timing cue, deliberate untitled lines and residual actor ambiguities retain their existing roles.

Optional 1.11 adds the confirmed speaker to one DLC line in English and Japanese. Three unresolved source speech keys and the earlier recipe choices retain their existing behavior.

Optional 1.12 assigns two Kokkuri lines and one Shibito line using the original scene-title, wait, and voice metadata. It uses the same native source files as 1.11.
