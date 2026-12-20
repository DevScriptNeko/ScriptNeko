# Ley-Line reward JPEG codec

GPL-3.0-only. This extension handles pinned, ordinary RGB JPEG reward sheets from Ley-Line II and III. It uses the SDK atlas layout and exports a single native JPEG. Editing requires opaque pixels and original tile dimensions. JPEG recompression is lossy across the whole canvas. Application metadata, including possible embedded thumbnails, remains unchanged. The codec rejects mean channel error above 2.0. No-op exports preserve the entire original file. No game files are included.

## Stored interface images

The additional adapter verifies fixed header digests, original geometry and lengths. It preserves the native header and byte layout.

* Three thumbnails in Ley-Line II use GE3 horizontal prediction. The encoder retains every literal token and the trailing zero, updating only each literal's data byte.
* The sound layouts contain full raw BGRA planes with an opaque noncanonical field left untouched.
* Four Ley-Line III button sheets have 768-pixel rows of BGRA data, exactly three complete 88-row states. The declared 352-row outer canvas exceeds the stored content. The editor exposes only the 264 stored rows, without inserting a fourth state. Native runtime presentation was not tested.
* One uncompressed bottom-up BGR24 TGA has no TGA 2.0 footer. Its original origin and descriptor remain unchanged.

Format evidence comes from static archive layouts and native round trips. Background reference for GE is [GARbro's format reader](https://github.com/morkt/GARbro/blob/master/ArcFormats/Softpal/ImagePGD.cs). No third-party code or game content is embedded.
