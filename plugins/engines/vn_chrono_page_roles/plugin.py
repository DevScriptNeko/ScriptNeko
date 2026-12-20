# SPDX-License-Identifier: GPL-3.0-only
from .native import UPGRADE
from .cumulative_roles import CumulativePageRoles


def setup(context):
    for adapter in UPGRADE.values():
        context.register_format(adapter())
    context.register_format(CumulativePageRoles())
