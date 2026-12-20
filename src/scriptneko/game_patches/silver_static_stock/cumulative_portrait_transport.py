# SPDX-License-Identifier: GPL-3.0-only
"""Require every localized resource delta to reproduce its canonical native export."""

from plugins.vn_silver_case_face_names.face_contact_archive import KEY as EN_KEY
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import GameAssetError, NativePackageContext

from plugins.vn_silver_case_face_names import japanese_portrait_names as ja
from .cumulative_patch_transport import CumulativePatchTransport
from plugins.vn_silver_case_face_names.joint_portrait_resources import SilverCasePortraitResources
from .joint_resource_wire import canonical_resource_outputs


class CumulativePortraitTransport(CumulativePatchTransport):
    @staticmethod
    def canonical_resource_outputs(sources, targets, config, stock, *, context, check):
        # A patch request retains its recipe, but the locale is carried by the
        # native edits. A graphics-only edit can be canonical in both branches.
        for locale, face_key in (('en', EN_KEY), ('ja', ja.KEY)):
            lane = NativePackageContext(locale, context.target_locale)
            try:
                return canonical_resource_outputs(sources, targets, config, stock, context=lane, check=check,
                                                  codec=SilverCasePortraitResources(), face_key=face_key)
            except PatchError as error:
                if error.code != 'output_changed':
                    raise
            except GameAssetError as error:
                if error.code not in {'identity', 'metadata', 'contact_alias', 'output_changed'}:
                    raise
        raise PatchError('output_changed')
