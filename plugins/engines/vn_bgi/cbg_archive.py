# SPDX-License-Identifier: GPL-3.0-only
"""Explicit CBG1 native-byte transport; original raw ARC20 stays unchanged."""
from collections.abc import Mapping
from .archive import BgiArc20Codec, _fail
from .cbg1 import MAGIC


class BgiArc20Cbg1Codec(BgiArc20Codec):
    codec_id = 'vn_bgi:arc20-cbg1'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'name_encoding'}
                or config['variant'] != 'arc20-cbg1-native-v1'
                or config['name_encoding'] not in ('cp932', 'utf-8')):
            _fail('config', 'Select the explicit native CBG1 ARC20 transport and name encoding')

    def _plain(self, source, offset, size):
        header = self._read(source, offset, min(48, size))
        if len(header) != 48 or header[:16] != MAGIC or header[46:48] != b'\x01\0':
            _fail('inner_format', 'Only native CBG version1 is admitted by this ARC20 variant')

    def _readable(self, source, offset, size):
        """Opaque stored bytes are needed to verify unselected native members.

        This performs no inner decode. Selected edits still pass _plain on the
        original and replacement, and the image codec admits only exact CBG1.
        """
