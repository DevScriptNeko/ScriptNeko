# SPDX-License-Identifier: GPL-3.0-only
"""Indexed direct dialogue in the pinned Iwaihime Windows script."""
from collections.abc import Mapping
from dataclasses import replace
from struct import unpack_from
import re

from scriptneko.sdk import ArchiveIndex
from . import lzss, scenario_package as scenario, window_text
from .extra_text import EXPECTED

PACKAGE = 'vn_cri_iwaihime:scenario-indexed-actor-links'
CONFIG = {'variant': 'iwaihime-steam-indexed-actor-links-v1'}
MESSAGE = re.compile(rb'[\x45\x46]\xff\xff(..)(..)\0\0', re.S)
NAMED = re.compile(rb'\x4f\x0d\0\x01\0\x47\x0d\0(..)\0\0\x44....\x59' + MESSAGE.pattern, re.S)
AUTHORED = b'\x4f\x0d\0\x01\0\x47\x0d\0'


def checked(condition):
    if not condition:
        scenario.fail('lineage', 'Iwaihime message ordinals or authored speaker routes differ from the installed edition')


def index_claims(raw, prior):
    # The parent validates the packed script hash before this function is reached.
    bounds = unpack_from('<' + 'I12x' * 15, raw)
    summary = bounds[-1]
    checked(len(raw) - summary == 256)
    counts = unpack_from('<' + 'I12x' * 16, raw, summary)
    checked(counts[0] == 0 and sum(counts[1:14]) == counts[14] == 20305 and counts[-1] == 0xffffffff)
    named = {}
    seen = set()
    for number in range(1, 14):
        section = raw[bounds[number]:bounds[number + 1]]
        orders = []
        physical = {}
        for record in MESSAGE.finditer(section):
            ordinal = int.from_bytes(record[1], 'little')
            key = int.from_bytes(record[2], 'little')
            checked(key in prior)
            orders.append(ordinal)
            physical[record.start()] = key
            seen.add(key)
        expected = list(range(counts[number]))
        checked([i for i in orders if i != 0xffff] == expected)
        checked(orders.count(0xffff) == (27 if number == 6 else 0))
        count = 0
        for match in NAMED.finditer(section):
            key = int.from_bytes(match[3], 'little')
            actor = int.from_bytes(match[1], 'little')
            checked(key not in named and physical.get(match.start() + 18) == key)
            if key in window_text.LABELS:
                checked(actor == window_text.LABELS[key] and match[0][18] == 0x46)
            else:
                checked(actor < 91 and match[0][18] == 0x45)
            named[key] = actor
            count += 1
        checked(count == section.count(AUTHORED))
    checked(len(seen) == 20330 and seen == prior.keys() - EXPECTED['window'] - EXPECTED['history'])
    checked(len(named) == 10477 and len(prior) == 20387)
    for key in window_text.LABELS:
        checked(named.pop(key, None) == window_text.LABELS[key])
    for key, actor in prior.items():
        if actor is not None:
            checked(named.get(key) == actor)
    extra = {key: actor for key, actor in named.items() if prior[key] is None}
    checked(len(extra) == 24 and extra.keys() <= EXPECTED['direct'])
    return tuple(sorted((prior | extra).items()))


class IndexedScenario(window_text.IwaihimeWindowPackage):
    codec_id = PACKAGE

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            scenario.fail('config', 'Select the Iwaihime indexed speaker projection')

    def inspect(self, sources, config, *, context):
        previous = super().inspect(sources, config, context=context)
        raw = lzss.unpack(scenario.bounded(sources[scenario.SCRIPT]))
        claims = index_claims(raw, dict(previous.state.links))
        return ArchiveIndex(self.codec_id, previous.members, replace(previous.state, links=claims))

