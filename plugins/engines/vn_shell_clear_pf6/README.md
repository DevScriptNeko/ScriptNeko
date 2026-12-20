# The Shell clear Artemis PF6 codecs

This optional adapter reads the two exact clear PF6 archives named by the companion profile package. It exposes uihelp.adv.lock as a UTF-8 field with its original byte width. Part II also exposes seven fixed-size PNGs. Keep image dimensions and alpha unchanged. A replacement must fit the existing native extent.

The adapter uses the Pillow installation already supplied by ScriptNeko. Package source contains code and resource signatures only. The upstream [GARbro Artemis reader](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Artemis/ArcPFS.cs) served as a reference for the clear PF6 index framing. This adapter has an independently implemented writer.
