# SPDX-License-Identifier: GPL-3.0-only
from .graphics import Family, Icons, PakImages
from .texts import Lin, PakText
from .mirror import MirrorWad
from . import roles, matched, edition


def setup(context):
    context.register_archive_codec(MirrorWad())
    context.register_format(Lin())
    context.register_format(roles.Lin())
    context.register_format(matched.Lin())
    context.register_format(PakText())
    context.register_image_codec(PakImages())
    context.register_image_codec(Icons())
    context.register_image_codec(Family())
    context.register_format(edition.Lin())
    context.register_format(edition.SaveLabels())
    context.register_format(edition.Menu())
    context.register_image_codec(edition.Family())
