# SPDX-License-Identifier: GPL-3.0-only
from .dialogue import NspDialogue
from .package import NspScriptSet


def setup(context):
    context.register_format(NspDialogue())
    context.register_package_codec(NspScriptSet())
