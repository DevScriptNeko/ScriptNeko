# SPDX-License-Identifier: GPL-3.0-only
"""Compose the exact Raging Loop AVC and HDR edits before local packaging."""

from contextlib import contextmanager

from .game_patch_raging_loop_avc import after as avc_after
from .raging_reflection_route import prepare as reflection_prepare


@contextmanager
def after(previous, profile, plan, originals, scratch, check):
    with avc_after(previous,profile,plan,originals,scratch,check) as (outputs,extras):
        with reflection_prepare(profile,plan,outputs,originals,extras,scratch,check) as prepared:
            yield prepared
