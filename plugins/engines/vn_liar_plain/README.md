# Liar-soft RScript plain formats

This plugin handles qualified local XFL directories, modern 36-byte little-endian GSC scripts, WCG palette-pair rasters and WCG layers inside plain LWG bundles. It requires exact source identification through a separate profile. It contains no game assets and uses no game executable or protection bypass.

The GSC adapter exposes validated TXT message bodies and TXA continuations. It takes TXT speaker labels directly from the same instruction and leaves TXA speaker labels unset. It keeps the observed paired control sequence as a literal editor marker. For edits, it extends the pool with new strings and changes only the selected message operands. Original indices, other operands, jump addresses, data blocks and named entry tables are retained. It uses strict CP932. Other control-bearing records remain opaque.

XFL replacements preserve the directory's ordering and original payload area. WCG edits retain geometry, alpha and native header metadata. LWG writes also preserve layer positions, labels, directory order and empty layers. Each edited view is decoded again and compared to the replacement pixels.

Independent implementation based on layout facts from [GARbro's Liar-soft format modules](https://github.com/morkt/GARbro/tree/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Liar) (MIT) and the [LiarsoftTool opcode reference](https://github.com/Love-in-idleness/LiarsoftTool/blob/619b680741e2baedb7409ed4efb21aa95dd483b7/docs/GSC_OPCODE_REFERENCE.en.md) (GPL-3.0), checked against supplied local sources. No upstream source implementation is included.

