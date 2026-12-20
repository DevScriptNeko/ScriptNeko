# Majiro V3 PNG archives

This independent codec reads a contiguous Majiro V3 directory and replaces
individually selected PNG members. It keeps the directory order, original name
bytes and hashes, physical order and all unedited members. The register holds
no game assets. Compiled scripts and other resources are opaque.

The directory layout was checked against the MIT-licensed
[GARbro Majiro archive reader](https://github.com/morkt/GARbro/blob/master/ArcFormats/Majiro/ArcMajiro.cs).
