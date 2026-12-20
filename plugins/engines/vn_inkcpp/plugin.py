# SPDX-License-Identifier: GPL-3.0-only
"""Retain both existing formats and add a separate actor-bound variant."""
from .until_then import UntilThenInk, UntilThenTimedInk
from .roster import RosterInk


def setup(context):
    context.register_format(UntilThenInk())
    context.register_format(UntilThenTimedInk())
    context.register_format(RosterInk())
    from .fragments import Fragments
    context.register_format(Fragments())
    from .typing_lines import TypedLines
    context.register_format(TypedLines())
    from .selector_lines import SelectorLines
    context.register_format(SelectorLines())
    from .context_lines import ContextLines
    context.register_format(ContextLines())
