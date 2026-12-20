# SPDX-License-Identifier: GPL-3.0-only
from .package import Package
from .dialogue import English
from .ui import UI

def setup(context):
    context.register_package_codec(Package())
    context.register_format(English())
    context.register_format(UI())
