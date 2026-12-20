# SPDX-License-Identifier: GPL-3.0-only
"""Separate full nonempty standard/packed16 graphics closure candidate."""
from .investigations_metadata import load as load_metadata
from .investigations_graphics_package import InvestigationsGraphicsPackage
from .investigations_packed16_storage import InvestigationsExtendedBundle
from .investigations_rgba_image import fail
from .freeze import configuration

VARIANT='investigations-unity2022-reviewed-extended-graphics-catalog-v1'


class InvestigationsExtendedGraphics(InvestigationsGraphicsPackage):
    codec_id='vn_unity_container:investigations-reviewed-extended-graphics'

    @classmethod
    def load_scope(cls):
        return load_metadata('investigations_extended_rgba_scope.json')

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.children=tuple(InvestigationsExtendedBundle(cancellation) for _ in self.groups)

    @staticmethod
    def validate_config(config):
        if dict(configuration(config))!={'variant':VARIANT}:fail('config','Select exact extended Investigations graphics closure')
