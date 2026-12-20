# SPDX-License-Identifier: GPL-3.0-only
"""Isolated ordinary-host wiring for bounded Starnova prepared WebM movies."""
from contextlib import contextmanager
from functools import partial

from scriptneko.game_assets.plugins import _scope
from . import game_patch_starnova_core as core
from . import game_patch_starnova_guard as guard


def selections(plan,extras):
    return core.selections(dict(zip(('profile_id','version'),core.PROFILE)),plan,extras)


@contextmanager
def prepare_starnova_release(runtime,profile,plan,outputs,originals,extras,scratch,check):
    if not core.selections(profile,plan,extras):
        yield outputs,extras
        return
    with guard.trusted_tools(check) as tools, runtime.plugins.operation('vn_renpy_container',invocation=_scope()) as provider:
        codec = provider.archive_codecs['vn_renpy_container:rpa3-py2']
        with core.prepare_starnova_release(profile,plan,outputs,originals,extras,scratch,check,
                                          codec=codec,verify_movie=partial(guard.validate,tools=tools)) as result:
            yield result
