# SPDX-License-Identifier: GPL-3.0-only
"""Private host wiring for the exact Sound of Drop RPA media merge."""
from contextlib import contextmanager
from functools import partial

from scriptneko.game_assets.plugins import _scope
from . import game_patch_sound_drop_core as core
from . import game_patch_sound_drop_guard as guard


def selections(plan, extras):
    # Intake has no selected profile object. Exact edition pins are checked
    # here; the actual project's profile is checked independently at build.
    profile = dict(zip(('profile_id','version'),core.PROFILE))
    return core.selections(profile,plan,extras)


@contextmanager
def prepare_sound_drop_release(runtime, profile, plan, outputs, originals, extras, scratch, check):
    chosen = core.selections(profile,plan,extras)
    if not chosen:
        yield outputs,extras
        return
    with guard.trusted_tools(check) as tools, runtime.plugins.operation('vn_renpy_container',invocation=_scope()) as provider:
        codec = provider.archive_codecs['vn_renpy_container:rpa3-py2']
        verify = partial(guard.validate,tools=tools)
        with core.prepare_sound_drop_release(profile,plan,outputs,originals,extras,scratch,check,
                                             codec=codec,verify_movie=verify) as result:
            yield result
