# SPDX-License-Identifier: GPL-3.0-only
"""Choose a bounded canonical Root Double repack for dense and sparse edits."""
from . import sn_compact, sn_text


MAX_PACKED=16*1024**2


def build(stock,original,revised):
    compact,spans=sn_compact.pack_preserving(stock,original,revised)
    if spans and len(compact)<=MAX_PACKED:
        return compact,spans
    # Dense edits can invalidate many reusable stock history regions. Keep
    # the usual local compressor for those inputs; stock binding is enforced
    # separately by the installer writer using the same C/X-only format.
    target=sn_text.pack_scenes(revised)
    fallback=sn_text.lzss.pack(target)
    sn_text.require(len(fallback)<=MAX_PACKED,'Edited SN archive exceeds packed size limit')
    sn_text.require(sn_text.lzss.unpack(fallback)==target,'Dense native LZSS output did not re-open')
    return fallback,[]
