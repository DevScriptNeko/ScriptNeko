# SPDX-License-Identifier: GPL-3.0-only
"""Exact protected spans in the qualified local build."""

from hashlib import sha256
import json
import re

from plugins.vn_alicesoft_system4 import ain6
from scriptneko.sdk import FormatError

WINDOW = re.compile('[0-9]+%[ .]+[A-Za-z]*')
POSSIBLE_PRINTF = re.compile("%(?:\\d+\\$)?[-+ #0']*(?:\\*|\\d+)?(?:\\.(?:\\*|\\d*))?(?:hh|ll|I32|I64|[hljztLw])?[diuoxXfFeEgGaAcCsSpnZ%]")
ANCHORS = {13122: 'e85744704cde221fcd7fca3394a965e866fcc4f6e2ba1f815b525ab56b6a926c', 13129: 'c5d01713259ddb27d0bc0c6082cfaa61cdc13723559a0e6fb8355d7aecd2380f', 17293: 'c143a1dc1675cfd851f537f93996a69c29196a23edb56e0607d804dc68e6d4aa', 17308: 'c143a1dc1675cfd851f537f93996a69c29196a23edb56e0607d804dc68e6d4aa', 17855: '29d95c11ab2343d346d6538f0729c4139ded8fa8a5c2245fb2cc34d90ebd73dd', 19460: '722835bc59e6317b0c2603e81e57c4d69f01fc380391dfac9c288e9d3065824f', 20797: 'b7f0f2c0f80c21360beca5a2ac546f4f0517beeb74e57596beaab126618907de', 24289: '4622075fc7fd88b0fa3caee63571d1e9769a051aabe1c81e203ae3257511d787', 35259: 'd9e85164bdd1a37fe6bcec3a668abb96842fbad992b81ef57970f191810550b6', 40505: 'bc080e95edca28eaa0bb9e9c691273ce6b9ef3bbdef4f46f4b703dd1c2acd87e', 41526: 'e85744704cde221fcd7fca3394a965e866fcc4f6e2ba1f815b525ab56b6a926c', 42068: 'fca7f735809aed7cae92ce8ac07042ec89871749a495c6b4d1a03e32073bb368', 42073: '7ae8247a6c10bec7b111c0155346eb7e5ad25fe3cfe0cd12a5e48c4d32c4d392', 42898: 'e807dfad00dd58c8a2a3ed1b6ad1f89f4125af41cccee3c65df29c01acd99031', 47242: 'b2a64bb30c143cc6992bd1e1e1f8dae22da4052371cab1b1a651167f8529f49c', 56264: 'ffb24838b9cf1f5038bc1433a6a7cf9029efd5019b2c77e7f2b0f79449abcf98', 57212: 'a1da1e4955dae5472ec6a250baa9f56c0fa99da61eb1f9cdb63952a4c459c07a', 59554: 'c21159aa4326cf0248808627cb94d5ba6eba2c690f34841c9eeda58a73d67a19', 59555: '8a019aa4c2ec7c9cb25425c1649c600957ce8ce221e288c7fbc7a3fb132ae0b7', 59629: 'ffb9620f1b1ddbfc94f444b00e3125ab13839e5aa9429234ddf4b56036ebf3f7'}


def windows(text):
    if not isinstance(text,str) or not text.strip() or len(text)>ain6.MAX_MESSAGE:
        return None
    controls = ain6.CONTROLS.findall(text)
    if not controls or any(symbol!='%' for symbol in controls):
        return None
    spans = tuple(WINDOW.finditer(text))
    if len(spans)!=len(controls):
        return None
    values = []
    for window in spans:
        stop = window.end()
        if stop<len(text) and text[stop].isascii() and text[stop].isalnum():
            return None
        prefix = text.index('%',window.start(),stop)
        candidate = POSSIBLE_PRINTF.match(text,prefix)
        if candidate and candidate.end()>stop:
            return None
        values.append((window.group(),candidate.group() if candidate else None))
    return tuple(values)


def signature(text):
    protected = windows(text)
    if protected is None:
        return None
    return sha256(json.dumps(protected,separators=(',',':')).encode()).hexdigest()


def source_literal(row,text):
    if row not in ANCHORS:
        return ain6.literal(text)
    if signature(text)!=ANCHORS[row]:
        raise FormatError('literal','AIN6 protected percent expression changed')
    return True


def target_literal(key,baseline,text):
    row = int(key.removeprefix('msg-'))
    if row in ANCHORS:
        return signature(baseline)==signature(text)==ANCHORS[row]
    return ain6.literal(text)
