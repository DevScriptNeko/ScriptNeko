# SPDX-License-Identifier: GPL-3.0-only
"""Optional, silent, local Bink 2 previews using the existing pinned decoder."""
import subprocess

from .prepared_kb2j import decoder_lease


def available():
    from scriptneko.game_assets.contracts import GameAssetError
    try:
        with decoder_lease(lambda: None):
            return True
    except (OSError, GameAssetError):
        return False


def convert_bink(source, target, limit):
    # This decoder cannot reliably decode the games' Bink audio. Never mux
    # a broken track. Playback never modifies a game file or a patch.
    with decoder_lease(lambda: None) as tool:
        source.seek(0)
        if source.read(4) not in (b'KB2i', b'KB2j'):
            raise ValueError('Unsupported Bink revision')
        # Synchronize the OS handle even when BufferedReader satisfied seek
        # inside its buffer. The decoder inherits the underlying file position.
        source.seek(0, 2)
        source.seek(0)
        args = [str(tool), '-nostdin', '-v', 'error', '-xerror', '-n',
                '-protocol_whitelist', 'pipe', '-format_whitelist', 'bink',
                '-threads', '2', '-i', 'pipe:0', '-map', '0:v:0', '-an',
                '-map_metadata', '-1', '-map_chapters', '-1',
                '-vf', "scale=w='min(960,iw)':h=-2:flags=bilinear",
                '-pix_fmt', 'yuv420p', '-c:v', 'libx264', '-threads', '2',
                '-preset', 'ultrafast', '-crf', '22', '-movflags', '+faststart',
                '-fs', str(limit), str(target)]
        try:
            subprocess.run(args, stdin=source, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True, timeout=300,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.SubprocessError as exc:
            raise OSError('Bink preview failed') from exc
        if not 0 < target.stat().st_size < limit:
            raise OSError('Invalid Bink preview size')
