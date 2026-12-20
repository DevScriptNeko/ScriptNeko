# SPDX-License-Identifier: GPL-3.0-only
from .edo_game6_archive import EdoGame6Archive


def setup(context):
    context.register_archive_codec(EdoGame6Archive())
