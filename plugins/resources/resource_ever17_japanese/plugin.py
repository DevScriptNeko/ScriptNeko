# SPDX-License-Identifier: GPL-3.0-only
from .japanese_mes import Ever17JapaneseMes


def setup(context):
    context.register_format(Ever17JapaneseMes())
