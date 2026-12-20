# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in Softpal PAC canvas edits with independently preserved native crops."""
from collections.abc import Mapping
from struct import unpack_from

from .archive import SoftpalPac, fail, read


class ClockworkDisjointSharedGePac(SoftpalPac):
    codec_id = 'vn_softpal:clockwork-disjoint-shared-ge-pac'

    @staticmethod
    def validate_config(config):
        SoftpalPac.validate_config(config)
        if not isinstance(config,Mapping) or config.get('independent_shared_ge') is not True:
            fail('config','Disjoint GE canvas editing requires independent native crop projection')

    def _editable_windows(self, source, records, dependencies):
        rectangles = super()._editable_windows(source, records, dependencies)
        for base in set(dependencies.values())-rectangles.keys():
            width,height = unpack_from('<2I',read(source,records[base].start,40),12)
            rectangles[base] = (0,0,width,height)
        return rectangles
