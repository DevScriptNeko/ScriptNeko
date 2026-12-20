# SPDX-License-Identifier: GPL-3.0-only

"""Dispatch stock patch writers for the two cumulative Silver Case profiles."""

from scriptneko.sdk import NativePackageContext

from .silver_static_stock import all_scene_wire
from .silver_static_stock.cumulative_patch_transport import CumulativePatchTransport
from .silver_static_stock.cumulative_portrait_transport import CumulativePortraitTransport
from .silver_static_stock.pins import CONFIG, LEVELS, STOCK
from .silver_static_stock.standalone import ManagedTransport, StandaloneLevel


ENGLISH = ('profile_the_silver_case:windows-steam-476650-full-static-scene-corpus', '2.15.0')
BILINGUAL = ('profile_the_silver_case:windows-steam-476650-full-static-scenes-and-localized-portraits', '2.16.0')
_OPTIONS = dict(scene=all_scene_wire, managed=ManagedTransport(),
                standalone=tuple(StandaloneLevel(source) for source in LEVELS))
_CONTEXT = NativePackageContext('en', 'pl')
_ENGLISH = CumulativePatchTransport(CONFIG, STOCK, _CONTEXT, profile=ENGLISH, **_OPTIONS)
_BILINGUAL = CumulativePortraitTransport(CONFIG, STOCK, _CONTEXT, profile=BILINGUAL, **_OPTIONS)
_TRANSPORTS = {ENGLISH: _ENGLISH, BILINGUAL: _BILINGUAL}
FILES = _BILINGUAL.FILES
algorithm = _BILINGUAL.algorithm
is_standalone = _BILINGUAL.is_standalone
needs_midblock = _BILINGUAL.needs_midblock
needs_short = _BILINGUAL.needs_short
other = _BILINGUAL.other
write_standalone = _BILINGUAL.write_standalone


def selected(profile, plan, outputs, extras):
    transport = _TRANSPORTS.get((profile.get('profile_id'), profile.get('version')))
    return transport is not None and transport.selected(profile, plan, outputs, extras)


def write(profile, *args, **kwargs):
    return _TRANSPORTS[(profile['profile_id'], profile['version'])].write(profile, *args, **kwargs)
