# SPDX-License-Identifier: GPL-3.0-only
from .rare_actor_sdk import RootDoubleRareActorScene


def setup(context):
    context.register_format(RootDoubleRareActorScene())
