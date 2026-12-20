# SPDX-License-Identifier: GPL-3.0-only
"""Separate compact Gahkthun native archive and layer codecs."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import ImageDocument
from . import lwg, xfl

from . import compact_lwg, compact_xfl, direct_lwg_reflow


class GahkthunCompactXfl(xfl.LiarXfl):
    codec_id = 'vn_liar_plain:gahkthun-compact-xfl'

    def rebuild(self, source, index, replacements, output, config):
        compact_xfl.rebuild(self, source, index, replacements, output, config)


class GahkthunCompactLwg(lwg.LiarLwg):
    codec_id = 'vn_liar_plain:gahkthun-compact-lwg'

    def decode(self, raw, config):
        return replace(super().decode(raw, config), codec_id=self.codec_id)

    def encode(self, document, replacements, config):
        if (type(document) is ImageDocument and len(document.raw)==82557771
                and sha256(document.raw).hexdigest()==direct_lwg_reflow.STOCK):
            return direct_lwg_reflow.encode_document(self, document, replacements, config)
        appended = super().encode(document, replacements, config)
        return compact_lwg.compact(document.raw, appended)
