# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec
from .rei_fixed_ui import ReiFixedUI


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_rei_fixed_ui:loose',version='1.0.0'))
    context.register_format(ReiFixedUI())
