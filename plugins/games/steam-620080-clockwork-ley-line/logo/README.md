# A Clockwork Ley-Line — prepared MPEG-1 logo

Enable the optional plugin, select its recipe manually, and import the exact `movie/logo.mpg` and `movie/logo.wmv` from the installed Steam game. In the patch creator’s additional files drawer, choose the folder `scriptneko-clockwork-logo` containing only `logo.mce`.

The envelope has the eight-byte header `SNMCE1\0\0` and the two matching 33,333-byte MPEG-1 B-pictures in native order, including their picture headers. Supply content you have the right to use. The approved local FFmpeg verifier is selected with `SCRIPTNEKO_CLOCKWORK_LOGO_TRUSTED_FFMPEG`.

The installer changes only display frames 133 and 134, numbered from zero. Audio and timing are preserved. The original WMV file is required for verification and remains unchanged. Codec selection during gameplay depends on the installation.
