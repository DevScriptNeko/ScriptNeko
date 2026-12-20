"""Narrow helpers for native codecs. Import public names from scriptneko.sdk."""
from struct import unpack_from

from scriptneko.game_assets import GameAssetError
from scriptneko.game_patches.delta import BLOCK as DELTA_BLOCK_BYTES, MAX_BYTES

from ._scope import current


def check_cancellation():
    """Observe the active invocation without exposing its mutable context."""
    invocation = current.get()
    if invocation is not None:
        invocation.cancellation.check()


def stock_delta_geometry(before, after):
    """Return a compatible long stock-delta layout, or None for unsupported sizes."""
    from scriptneko.game_patches import midblock_window
    from scriptneko.game_patches.errors import PatchError
    from scriptneko.game_patches.norco_full_stock_delta import widths

    block = DELTA_BLOCK_BYTES
    if (type(before) is not int or type(after) is not int
            or not block <= before <= MAX_BYTES or not block <= after <= MAX_BYTES):
        return None
    last_width = after if after < 2 * block else block + after % block
    if last_width <= before:
        return 'edge'
    if midblock_window.valid_sizes(before, after):
        return 'midblock'
    try:
        widths(before, after)
    except PatchError:
        return None
    return 'balanced'


def _validate_dib24(raw, width):
    """Only square RGB24 icon DIBs with a 40-byte header and an AND mask."""
    if type(raw) is not bytes or type(width) is not int or not 1 <= width <= 255:
        raise GameAssetError('geometry', 'Expected a bounded 24-bit icon DIB')
    stride = ((width * 24 + 31) // 32 + (width + 31) // 32) * 4
    if (len(raw) != 40 + width * stride
            or unpack_from('<IiiHHI', raw) != (40, width, width * 2, 1, 24, 0)
            or unpack_from('<I', raw, 32)[0] != 0):
        raise GameAssetError('geometry', 'Expected a square uncompressed 24-bit icon DIB')


def decode_dib24_icon(raw, width):
    """Decode straight RGBA pixels including the native icon mask."""
    from scriptneko.game_patches.tokyo_pe_author import icon_read

    _validate_dib24(raw, width)
    return icon_read(raw, width, 24)


def encode_dib24_icon(raw, width, rgba):
    """Replace only opaque RGB pixels and verify the resulting icon."""
    from scriptneko.game_patches.tokyo_pe_author import icon_render

    _validate_dib24(raw, width)
    if type(rgba) is not bytes or len(rgba) != width * width * 4:
        raise GameAssetError('geometry', 'Expected a matching RGBA icon frame')
    return icon_render(raw, width, 24, rgba)
