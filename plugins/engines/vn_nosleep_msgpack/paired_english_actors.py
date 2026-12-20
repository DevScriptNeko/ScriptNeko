# SPDX-License-Identifier: GPL-3.0-only
"""Add only paired authored actor links from the exact English sources."""
from collections import Counter, defaultdict
from copy import deepcopy
from threading import Lock

from scriptneko.sdk import GameAssetError

from .chara_metadata import actors
from .linked_package import META
from .nosleep_controlled import NoSleepControlledPackage
from .paired_english_authority import APPROVED, PINS
from .psync_code import SCENE_KEY, constant, load_code, tagged


def signature(values, records, index, opcode, name):
    operation, symbol, arity = records[index]
    if operation != opcode or constant(values, symbol) != name or arity not in (2, 3, 4):
        return None
    if index <= arity or records[index + 1:index + 2] != [(47, -1, -1)]:
        return None
    receiver, *args = records[index - arity - 1:index]
    if opcode == 30:
        if receiver != (9, symbol, -1):
            return None
    elif receiver[0] != 2 or receiver[2] != -1 or constant(values, receiver[1]) != 'LoadManager':
        return None
    if any(arg[0] != 9 or arg[2] != -1 for arg in args):
        return None
    actor, text, *flags = (constant(values, argument[1]) for argument in args)
    role = tagged(actor, 23, {'type', 'value'})
    localized = tagged(text, 12, {'text', 'label'})
    if not role or role['type'] != 'CharaId' or type(role['value']) is not int:
        return None
    if not localized or localized['text'] is not None or type(localized['label']) is not str:
        return None
    label = SCENE_KEY.fullmatch(localized['label'])
    if not label or any(type(flag) is not bool for flag in flags):
        return None
    return label.groups(), role['value']


def paired_links(data, names, check):
    links = defaultdict(set)
    rejected = defaultdict(set)
    paths = set()
    statistics = Counter()
    for path in sorted(names):
        check()
        for record in load_code(data[path]).values():
            values, methods = record['values'], record['methods']
            for method, body in methods.items():
                commands = body['codes']
                if method.endswith('__Preload'):
                    continue
                pending = {candidate for index, (op, symbol, _) in enumerate(commands)
                           if op == 30 and constant(values, symbol) == 'Talk'
                           and (candidate := signature(values, commands, index, 30, 'Talk'))}
                if not pending:
                    continue
                preload = methods.get(method + '__Preload', {}).get('codes', [])
                loaded = defaultdict(set)
                for index, (op, symbol, _) in enumerate(preload):
                    if op == 28 and constant(values, symbol) == 'PreloadTalk':
                        candidate = signature(values, preload, index, 28, 'PreloadTalk')
                        if candidate:
                            key, role = candidate
                            loaded[key].add(role)
                for key, role in pending:
                    if loaded[key] == {role}:
                        links[key].add(role)
                        paths.add(path)
                        statistics['corroborated_method_key_actor'] += 1
                    else:
                        rejected[key].add(role)
                        statistics['uncorroborated_method_key_actor'] += 1
    return links, rejected, paths, statistics


class ExactEnglishActors(NoSleepControlledPackage):
    """Validate exact stock actor carriers and extend only names tied by both calls."""

    codec_id = 'vn_nosleep_msgpack:controlled-native-paired-english-actors'
    version = '1.0.0'

    def __init__(self, check=lambda: None):
        super().__init__(check)
        pins, approved = PINS, APPROVED
        self.actor_files = tuple(sorted(pins))
        self.expected = (bytes.fromhex(pins[META]), *(bytes.fromhex(pins[name]) for name in self.actor_files if name != META))
        self.actor_files = tuple(name for name in self.actor_files if name != META)
        self.approved = approved
        self.extension_lock = Lock()
        self.extended = None

    def validate_context(self, config, *, context):
        super().validate_context(config, context=context)
        if config['language'] != 'en':
            raise GameAssetError('context', 'This actor extension requires exact English sources')

    def roster(self, metadata, code, signature):
        if signature != self.expected:
            raise GameAssetError('variant', 'The original actor metadata and scripts must match exactly')
        with self.extension_lock:
            if self.extended is not None:
                return self.extended
            source = dict(zip(self.actor_files, code, strict=True))
            inherited = super().roster(metadata, source.values(), signature)
            linked, unconfirmed, _, _ = paired_links(source, source, self.check)
            extra = deepcopy(inherited)
            native = actors(metadata)
            for (scene, key), role in self.approved.items():
                if linked[scene, key] != {role} or (scene, key) in unconfirmed or key in extra[scene]:
                    raise GameAssetError('variant', 'A qualified source actor could not be verified')
                extra[scene][key] = native[role]
            self.extended = extra
            return self.extended
