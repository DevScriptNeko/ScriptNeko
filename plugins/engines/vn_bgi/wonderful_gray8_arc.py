# SPDX-License-Identifier: GPL-3.0-only
"""Admit a unique Gray8 mask while preserving the identical duplicate records."""

from hashlib import sha256

from .wonderful_bgr24_arc import Bgr24CollisionArc
from .wonderful_bgr24_stream import inspect, require


UNIQUE_SLOT = 56
STOCK_GRAY = '4e3773aa09f17313271e919a56cf877a5c020307a73f93db6447569384fa6758'


class Gray8CollisionArc(Bgr24CollisionArc):
    codec_id = 'vn_bgi:wonderful-gray8-edit-collision-arc'

    def validate_color(self, member, original, payload):
        if member.state.ordinal!=UNIQUE_SLOT:
            return super().validate_color(member,original,payload)
        require(sha256(original).hexdigest()==STOCK_GRAY and payload[:180]==original[:180],
                'Only the unique stock Gray8 mask may be replaced')
        inspect(payload,depth=8)
