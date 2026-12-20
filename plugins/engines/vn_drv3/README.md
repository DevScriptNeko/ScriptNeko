# Danganronpa V3 clear data provider

Independent local-only CPK, SPC, STX, WRD and SRD transport. The texture
catalogs store dimensions, storage mode, physical indices and bounds.
They contain no resource payload. The archive data and native revisions
are verified by exact profile fingerprints. LZ4 is a ScriptNeko game
asset dependency; SPC acceleration uses optional NumPy/Numba. The provider
reuses the bundled Iwaihime provider's generic clear CRI UTF-table reader.

Technical format references and license provenance are documented in
[the format notes](https://github.com/redssu/Harmony-Tools/wiki/Danganronpa-V3%27s-file-types-and-structure)
and [DRV3-Sharp](https://github.com/CaptainSwag101/DRV3-Sharp/tree/3155b11f225e2223dcdd4cc8555f0e051808e931).
