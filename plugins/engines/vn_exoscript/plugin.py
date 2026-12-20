# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec
from .story import Story
from .tables import Table
from .package import ScriptPair


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_exoscript:tsv', version='1.0.0'))
    context.register_package_codec(ScriptPair())
    context.register_format(Story())
    context.register_format(Table())
