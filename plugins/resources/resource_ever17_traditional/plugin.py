# SPDX-License-Identifier: GPL-3.0-only
from .native import Ever17TraditionalMes


def setup(context):
    context.register_format(Ever17TraditionalMes())
