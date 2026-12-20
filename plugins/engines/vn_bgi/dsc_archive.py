# SPDX-License-Identifier: GPL-3.0-only
"""Exact native-DSC1 transport; payload transformation stays in the format."""
from collections.abc import Mapping

from .archive import BgiArc20Codec, _fail
from .dsc import MAGIC, PAYLOAD_START


class BgiArc20Dsc1Codec(BgiArc20Codec):
    codec_id = 'vn_bgi:arc20-dsc1'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'name_encoding'}
                or config['variant'] != 'arc20-dsc1-native-v1'
                or config['name_encoding'] not in ('cp932', 'utf-8')):
            _fail('config', 'Select explicit native DSC1 transport and name encoding')

    def _plain(self, source, offset, size):
        if size < PAYLOAD_START or self._read(source, offset, 16) != MAGIC:
            _fail('inner_format', 'This ARC20 routing variant admits only exact native DSC1 members')

    def _readable(self, source, offset, size):
        """Return stored bytes for opaque unselected-member verification only.

        This applies no wrapper transform. Both original selected members and
        replacements still pass the exact DSC1 writer gate in _plain.
        """
