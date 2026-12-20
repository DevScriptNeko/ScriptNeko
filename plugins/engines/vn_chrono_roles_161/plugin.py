# SPDX-License-Identifier: GPL-3.0-only
from .formats import ChronoInterfaceAdditionalRoles, ChronoExtendedAdditionalRoles, ChronoAdjacentAdditionalRoles
from .literal_continuations import ChronoDirectLiteralRoles, ChronoRetainedLiteralRoles


def setup(context):
    context.register_format(ChronoInterfaceAdditionalRoles())
    context.register_format(ChronoExtendedAdditionalRoles())
    context.register_format(ChronoAdjacentAdditionalRoles())
    context.register_format(ChronoDirectLiteralRoles())
    context.register_format(ChronoRetainedLiteralRoles())
