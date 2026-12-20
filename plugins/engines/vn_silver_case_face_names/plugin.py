# SPDX-License-Identifier: GPL-3.0-only

from .face_contact_archive import LinkedFaceJson, SilverCaseFaceNamesArchive

from .joint_face_resources import SilverCaseFaceResources
from .joint_portrait_resources import SilverCasePortraitResources


def setup(context):
    context.register_archive_codec(SilverCaseFaceNamesArchive())
    context.register_format(LinkedFaceJson())
    context.register_package_codec(SilverCaseFaceResources())
    context.register_package_codec(SilverCasePortraitResources())
