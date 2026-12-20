# SPDX-License-Identifier: GPL-3.0-only
"""Match and validate exact local practice display fragments."""

from hashlib import sha256

MAX_CONTEXT = 1 << 16
MAX_RULES = 512
MAX_FRAGMENT = 4096


def changed_run(before, after):
    first = 0
    while first<min(len(before),len(after)) and before[first]==after[first]:
        first += 1
    old_end,new_end = len(before),len(after)
    while min(old_end,new_end)>first and before[old_end-1]==after[new_end-1]:
        old_end -= 1
        new_end -= 1
    return first,old_end,after[first:new_end]


def records(variants):
    if not 1<=len(variants)<=MAX_RULES:
        raise ValueError('Unexpected number of formatted practice aliases')
    result = []
    for before,after in variants.items():
        if not before.startswith('{') or not 1<=len(before)<=MAX_FRAGMENT or not 1<=len(after)<=MAX_FRAGMENT or before==after:
            raise ValueError('Unqualified formatted practice fragment')
        first,stop,value = changed_run(before,after)
        result.append((len(before),sha256(before.encode()).hexdigest(),first,stop,value))
    return tuple(sorted(result))


class PracticeAliases:
    def __init__(self, rows):
        if type(rows) is not tuple or not 1<=len(rows)<=MAX_RULES:
            raise ValueError('Practice aliases require bounded immutable rows')
        by_length = {}
        for length,digest,first,stop,value in rows:
            if (type(length) is not int or not 1<=length<=MAX_FRAGMENT
                    or type(digest) is not str or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest)
                    or type(first) is not int or type(stop) is not int or not 0<=first<=stop<=length
                    or type(value) is not str or len(value)>MAX_FRAGMENT or (first==stop and not value)):
                raise ValueError('A practice alias has an invalid fixed edit')
            by_digest = by_length.setdefault(length,{})
            if digest in by_digest:
                raise ValueError('Duplicate or ambiguous practice alias')
            by_digest[digest] = (first,stop,value)
        self.by_length = sorted(by_length.items(),reverse=True)

    def translate(self, display):
        if type(display) is not str or len(display)>MAX_CONTEXT or '{' not in display:
            return display
        chunks = []
        available = 0
        cursor = display.find('{')
        while cursor!=-1:
            for length,lookup in self.by_length:
                end = cursor+length
                if end>len(display):
                    continue
                fragment = display[cursor:end]
                digest = sha256(fragment.encode()).hexdigest()
                if digest not in lookup:
                    continue
                first,stop,value = lookup[digest]
                chunks.extend((display[available:cursor+first],value,display[cursor+stop:end]))
                available = end
                cursor = end-1
                break
            cursor = display.find('{',cursor+1)
        return ''.join((*chunks,display[available:]))
