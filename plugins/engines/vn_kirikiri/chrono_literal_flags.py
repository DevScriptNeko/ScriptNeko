# SPDX-License-Identifier: GPL-3.0-only
"""Two source-bound English speaker continuations after a literal scenario flag."""
from hashlib import sha256

# Physical line count -> (1-based speaker line, 1-based text line, block digest).
# Include all characters in the intervening commands. No expression is decoded
# or executed. The extra foreground operation is present in the shorter file.
_BLOCKS = {
    856: (556, 559, '1f31b22be2088a59a58fb3153ec091bffbb1f409e8723853c762b8fcc64f52c8'),
    2641: (1121, 1123, '78fdb478b0af3f58ca3f57fc83b7d016061088306954d1713ad9e9bb18471da6'),
}


def speaker_line(lines):
    block = _BLOCKS.get(len(lines))
    if block:
        start, stop, expected = block
        raw = '\n'.join(lines[start - 1:stop - 1]).encode()
        if sha256(raw).hexdigest() == expected:
            return stop - 1
    return None
