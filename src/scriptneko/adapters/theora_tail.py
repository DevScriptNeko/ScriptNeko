# SPDX-License-Identifier: GPL-3.0-only
"""Retain the final held frame in verified Theora previews."""
from hashlib import file_digest
from os import SEEK_END


# Zero-byte Theora packets repeat the previous image. FFmpeg has no next
# timestamp to fill a final run of repeats. Counts come from the video
# packets alone (both at 30 fps), independent of any longer audio stream.
# Clip bytes -> (SHA-256 of the entire isolated OGV, trailing empty packets).
_TAILS = {
    # 910630, credmovie.ogv, 550 video packets
    1_939_043: ('71ecd7e6d67f9bb1ee4e787c5b075d44302b194d7060a1d5a61500cdd99c5065', 22),
    # 460430, opening.ogv, 2910 video packets
    75_963_320: ('3e517de7e69adb579a5ddc882110b98479dd2a3c29dec0f26351e3b42d5c7f32', 11),
}


def hold_frames(source) -> int:
    """Return the number of frames to clone and rewind the seekable clip."""
    try:
        entry = _TAILS.get(source.seek(0, SEEK_END))
        if entry is None:
            return 0
        expected, frames = entry
        source.seek(0)
        return frames if file_digest(source, 'sha256').hexdigest() == expected else 0
    finally:
        source.seek(0)
